# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""写真から配色パレット（代表の色）を取り出す部品（core.platform）。標準ライブラリだけで動く。

- AI ではない。外のライブラリ（numpy など）も入れない。画素を数えて、色の箱を半分ずつに割っていく
  「メディアンカット」という昔からある方法だけを使う（T02）
- 透明な画素（透明度が半分より小さいもの）は数えない。数えると、透明の下に残っている黒が代表の色になる
- 色は R・G・B の上位 5 ビットでまとめて数える（32,768 通りまで）。写真のざらつきで、似た色が別々に数えられるのを防ぐ
- 色の数・画像の大きさ・パレットの名前には上限がある。パレットの書き出しは GIMP の .gpl（文字のファイル）
"""
from __future__ import annotations

import colorsys
import re
from typing import Dict, List, Sequence, Tuple

import unicodedata

COUNTS = (2, 12)
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
ORDERS = {"share": "多い順", "hue": "色相の順", "light": "明るい順"}
MAX_PIXELS = 400_000            # 読む画素の上限（480×480 に収めた画像は、これより小さい）
MAX_NAME = 40
MERGE_GAP = 24.0               # この距離（0〜441）より近い 2 色は、1 色にまとめる
BITS = 5
SHIFT = 8 - BITS
MIN_ALPHA = 128

RGB = Tuple[int, int, int]


class PaletteError(ValueError):
    pass


def check_count(n) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or not COUNTS[0] <= n <= COUNTS[1]:
        raise PaletteError(f"色の数は {COUNTS[0]}〜{COUNTS[1]} です")
    return n


def check_order(o) -> str:
    if o not in ORDERS:
        raise PaletteError("並べ方の選び方がちがいます")
    return o


def check_name(s) -> str:
    """パレットの名前。1 行の文字だけ。見えない文字・制御文字・改行は断る。"""
    if not isinstance(s, str):
        raise PaletteError("パレットの名前は文字で書いてください")
    s = unicodedata.normalize("NFC", s).strip()
    if not s or len(s) > MAX_NAME:
        raise PaletteError(f"パレットの名前は 1〜{MAX_NAME} 文字です")
    for c in s:
        if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"):
            raise PaletteError(f"パレットの名前に、見えない文字や制御文字（U+{ord(c):04X}）が入っています")
    return s


def hex_of(c: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*c)


def dist(a: RGB, b: RGB) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def pixels(data: bytes, bpp: int = 4, min_alpha: int = MIN_ALPHA) -> Tuple[List[RGB], int]:
    """RGBA の並びから、色の一覧と「数えなかった（ほぼ透明な）画素の数」を返す。"""
    if bpp != 4 or len(data) % 4:
        raise PaletteError("画素の並びが RGBA ではありません")
    if len(data) // 4 > MAX_PIXELS:
        raise PaletteError(f"画像が大きすぎます（{len(data) // 4:,} 画素、上限 {MAX_PIXELS:,}）。先に縮めてから読みます")
    out, skipped = [], 0
    for i in range(0, len(data), 4):
        if data[i + 3] < min_alpha:
            skipped += 1
        else:
            out.append((data[i], data[i + 1], data[i + 2]))
    return out, skipped


def naive_mean(px: Sequence[RGB]) -> RGB:
    """失敗の見本：全部の画素の平均。"""
    n = len(px) or 1
    return tuple(round(sum(p[k] for p in px) / n) for k in range(3))   # type: ignore[return-value]


def naive_top(px: Sequence[RGB], n: int) -> List[RGB]:
    """失敗の見本：まったく同じ色を数えて、多い順に n 色。"""
    count: Dict[RGB, int] = {}
    for p in px:
        count[p] = count.get(p, 0) + 1
    return [c for c, _ in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def histogram(px: Sequence[RGB]) -> Dict[Tuple[int, int, int], List[int]]:
    """5 ビットにまとめた色ごとの [画素の数, R の合計, G の合計, B の合計]。"""
    h: Dict[Tuple[int, int, int], List[int]] = {}
    for r, g, b in px:
        k = (r >> SHIFT, g >> SHIFT, b >> SHIFT)
        e = h.get(k)
        if e is None:
            h[k] = [1, r, g, b]
        else:
            e[0] += 1
            e[1] += r
            e[2] += g
            e[3] += b
    return h


def _sse(keys, h) -> float:
    """箱の中の色のばらつき（3 つの色の、重みつきの二乗のずれの合計）。"""
    w = sum(h[k][0] for k in keys)
    tot = 0.0
    for ch in range(3):
        s1 = sum(h[k][0] * k[ch] for k in keys)
        s2 = sum(h[k][0] * k[ch] ** 2 for k in keys)
        tot += s2 - s1 * s1 / w
    return tot


def _cut_median(keys, h, ch) -> int:
    """画素の数のちょうど半分のところで割る（昔ながらのメディアンカット）。"""
    half, acc = sum(h[k][0] for k in keys) / 2, 0
    for j, k in enumerate(keys):
        acc += h[k][0]
        if acc >= half:
            return j + 1
    return len(keys) - 1


def _cut_variance(keys, h, ch) -> int:
    """割ったあとの 2 つの箱のばらつきの合計がいちばん小さくなるところで割る。"""
    w = [h[k][0] for k in keys]
    v = [k[ch] for k in keys]
    tw, t1, t2 = sum(w), sum(a * b for a, b in zip(w, v)), sum(a * b * b for a, b in zip(w, v))
    best, at, w0, a1, a2 = None, 1, 0, 0, 0
    for j in range(len(keys) - 1):
        w0 += w[j]
        a1 += w[j] * v[j]
        a2 += w[j] * v[j] * v[j]
        w1 = tw - w0
        cost = (a2 - a1 * a1 / w0) + ((t2 - a2) - (t1 - a1) ** 2 / w1)
        if best is None or cost < best:
            best, at = cost, j + 1
    return at


def _widest(keys) -> int:
    spans = [max(k[ch] for k in keys) - min(k[ch] for k in keys) for ch in range(3)]
    return spans.index(max(spans))


def merge_close(colors: Sequence[Tuple[RGB, float]], gap: float = MERGE_GAP) -> List[Tuple[RGB, float]]:
    """近すぎる 2 色を、割合で重みをつけた平均の 1 色にまとめる。近いものがなくなるまでくり返す。"""
    cur = list(colors)
    while len(cur) > 1:
        best = min(((dist(a[0], b[0]), i, j) for i, a in enumerate(cur) for j, b in enumerate(cur) if i < j))
        if best[0] >= gap:
            break
        _, i, j = best
        (a, sa), (b, sb) = cur[i], cur[j]
        c = tuple(round((a[k] * sa + b[k] * sb) / (sa + sb)) for k in range(3))
        cur = [x for k, x in enumerate(cur) if k not in (i, j)] + [(c, sa + sb)]    # type: ignore[list-item]
    return sorted(cur, key=lambda t: (-t[1], t[0]))


def median_cut(px: Sequence[RGB], n: int, split: str = "variance", merge: bool = True) -> List[Tuple[RGB, float]]:
    """代表の色を最大 n 色。（色, 画素に占める割合）を、割合の多い順に返す。
    似た色（距離 24 未満）はまとめるので、n より少なくなることがある。
    split="median" は、割り方を昔ながらの半分にする（失敗の見本）。merge=False は、まとめない。"""
    n = check_count(n)
    cut = {"variance": _cut_variance, "median": _cut_median}[split]
    h = histogram(px)
    total = sum(e[0] for e in h.values())
    if not total:
        return []
    boxes = [list(h)]
    while len(boxes) < n:
        cand = [(_sse(keys, h) if split == "variance" else sum(h[k][0] for k in keys) * (1 + max(
            max(k[c] for k in keys) - min(k[c] for k in keys) for c in range(3))), i)
                for i, keys in enumerate(boxes) if len(keys) > 1]
        if not cand:
            break
        _, i = max(cand)
        ch = _widest(boxes[i])
        keys = sorted(boxes.pop(i), key=lambda k: (k[ch], k))
        j = min(max(cut(keys, h, ch), 1), len(keys) - 1)
        boxes += [keys[:j], keys[j:]]
    out = []
    for keys in boxes:
        cnt = sum(h[k][0] for k in keys)
        c = tuple(round(sum(h[k][1 + ch] for k in keys) / cnt) for ch in range(3))
        out.append((c, cnt / total))
    out = sorted(out, key=lambda t: (-t[1], t[0]))                 # type: ignore[assignment]
    return merge_close(out) if merge else out                       # type: ignore[arg-type]


def order(colors: Sequence[Tuple[RGB, float]], how: str) -> List[Tuple[RGB, float]]:
    check_order(how)
    if how == "share":
        return list(colors)
    def hls(c):
        return colorsys.rgb_to_hls(*(v / 255 for v in c[0]))
    if how == "hue":                       # 灰色（彩度がほぼ 0）は、色相が決まらないので、あとに回す
        return sorted(colors, key=lambda c: (hls(c)[2] < 0.08, hls(c)[0], -c[1]))
    return sorted(colors, key=lambda c: -hls(c)[1])


def min_gap(colors: Sequence[RGB]) -> float:
    """色どうしの、いちばん近い 2 色の距離（0〜441）。"""
    d = [dist(a, b) for i, a in enumerate(colors) for b in colors[i + 1:]]
    return min(d) if d else 0.0


def near_share(px: Sequence[RGB], c: RGB, radius: float = 40.0) -> float:
    """c から radius 以内の色の画素の割合。"""
    return sum(1 for p in px if dist(p, c) <= radius) / (len(px) or 1)


def text_color(c: RGB) -> str:
    """色の上に書く文字の色（白か黒）。明るさで決める。"""
    y = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    return "#000000" if y > 140 else "#FFFFFF"


def gpl_text(name: str, colors: Sequence[RGB]) -> str:
    """GIMP のパレット（.gpl）の文字。色の名前は #RRGGBB。"""
    name = check_name(name)
    lines = ["GIMP Palette", f"Name: {name}", f"Columns: {min(len(colors), 6)}", "#"]
    lines += [f"{r:3d} {g:3d} {b:3d}\t{hex_of((r, g, b))}" for r, g, b in colors]
    return "\n".join(lines) + "\n"


def file_names(n: int) -> Tuple[str, str]:
    n = check_count(n)
    return f"palette-{n}.png", f"palette-{n}.gpl"


def describe(colors: Sequence[Tuple[RGB, float]], skipped: int) -> List[str]:
    out = [f"{i}. {hex_of(c)}（{s * 100:.0f}%）" for i, (c, s) in enumerate(colors, 1)]
    if skipped:
        out.append(f"透明に近い画素 {skipped:,} 個は数えていません")
    return out
