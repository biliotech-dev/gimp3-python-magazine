# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-63：印刷の細かい検査（小さい文字・細い線・黒の種類）の、GIMP がなくても動く部分。

- 文字の大きさは、画素ではなくポイント（pt）で見る。pt = 画素 × 72 ÷ 画像の解像度（ppi）
- 細い線は、画素の「インキの濃さ」を足して太さを出す。アンチエイリアスで薄く広がった線も、太さは同じに数える
- 黒は、CMYK のプロファイルで直してから、K だけの黒か、何色を重ねた黒かを見る。RGB の (0,0,0) を K100 とは見なさない
- 結果は目安。「合格」とは言わない（印刷所のチェックと、自分の目での確かめが要る）（T17）
"""
from __future__ import annotations

import errno
import math
import os
import stat
from array import array
from collections import deque
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple

MODES = {"preview": "見るだけ（書き出さない）", "mark": "印をつけた画像を書き出す"}
MIN_PT = (3.0, 20.0, 6.0)          # 文字のいちばん小さい大きさ（下限・上限・既定）
LINE_PT = (0.05, 3.0, 0.3)         # 線のいちばん細い太さ（0.3pt ≒ 0.1mm）
SMALL_BLACK_PT = 12.0              # これより小さい文字が 2 色以上の黒なら知らせる
PPI_RANGE = (72.0, 2400.0)
MAX_PIXELS = 20_000_000
INK_FLOOR = 13                     # インキの濃さ 5% より薄い画素は、線の一部と見ない（紙の白のゆらぎ）
LINE_MIN_LEN = 6                   # 長い向きにこれだけ続かないものは、線ではなく点
DARK = 0.25                        # 明るさ（0〜1）がこれより暗い色を「黒っぽい」とする
INK_ON = 0.05                      # CMYK のインキが 5% をこえたら「使っている」とする
MAX_REGIONS = 8
REPORT = "finecheck.png"
NOTE = "結果は目安です。最後は印刷所のチェックと、自分の目で確かめてください"


class FineError(ValueError):
    pass


PROFILE_MAX = 20_000_000          # CMYK のプロファイルのファイルは 20MB まで


def read_profile_bytes(path) -> bytes:
    """プロファイルのファイルを、リンクをたどらずに開き（O_NOFOLLOW）、開いたものがふつうのファイルか fstat で確かめ、
    20MB+1 バイトまでだけ読む。名前で開き直さないので、調べたあとでリンクに入れかわっても読まない。"""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not getattr(os, "O_NOFOLLOW", 0) and os.path.islink(path):      # O_NOFOLLOW のない OS（Windows）
        raise FineError("プロファイルにリンク（ショートカット）は使えません。.icc のファイルそのものを選んでください")
    try:
        fd = os.open(path, flags)
    except OSError as e:
        if e.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)) or os.path.islink(path):
            raise FineError("プロファイルにリンク（ショートカット）は使えません。.icc のファイルそのものを選んでください") from None
        raise FineError("プロファイルのファイルがないか、開けません") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise FineError("プロファイルが、ふつうのファイルではありません")
        f = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with f:
        data = f.read(PROFILE_MAX + 1)
    if len(data) > PROFILE_MAX:
        raise FineError("プロファイルのファイルが大きすぎます（20MB まで）")
    if not data:
        raise FineError("ICC のプロファイルとして読めません。印刷所が配っている .icc・.icm を選んでください")
    return data

class TextInfo(NamedTuple):
    name: str
    size_px: float
    rgb: Tuple[int, int, int]
    box: Tuple[int, int, int, int]      # x, y, 幅, 高さ


class Region(NamedTuple):
    box: Tuple[int, int, int, int]      # x, y, 幅, 高さ
    pixels: int
    thick_px: float                     # 太さ（中央値）
    ink: float                          # 濃さ（中央値、0〜1）


def check_range(label: str, v: float, rng: Tuple[float, float, float]) -> float:
    v = float(v)
    if not rng[0] <= v <= rng[1]:
        raise FineError(f"{label}は {rng[0]:g}〜{rng[1]:g} にしてください")
    return v


def check_ppi(ppi: float) -> float:
    if not PPI_RANGE[0] <= ppi <= PPI_RANGE[1]:
        raise FineError(f"画像の解像度が {ppi:g}ppi です。{PPI_RANGE[0]:g}〜{PPI_RANGE[1]:g}ppi の画像だけを見ます")
    return ppi


def check_pixels(w: int, h: int) -> None:
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        raise FineError(f"画像が大きすぎます（{w}×{h}。{MAX_PIXELS // 10_000:,} 万画素まで）")


def px_to_pt(px: float, ppi: float) -> float:
    return px * 72.0 / ppi


def pt_to_px(pt: float, ppi: float) -> float:
    return pt * ppi / 72.0


def px_to_mm(px: float, ppi: float) -> float:
    return px * 25.4 / ppi


def naive_px_ok(size_px: float, min_px: float = 12.0) -> bool:
    """失敗の見本：画面のつもりで、画素の数だけで大きさを決める。"""
    return size_px >= min_px


def lightness(rgb: Sequence[int]) -> float:
    r, g, b = rgb[:3]
    return (299 * r + 587 * g + 114 * b) / 255000.0


def ink_bytes(rgba: bytes) -> bytearray:
    """R'G'B'A u8 の並び → 画素ごとのインキの濃さ（0〜255）。透明は紙（インキなし）と見る。"""
    n = len(rgba) // 4
    out = bytearray(n)
    for i in range(n):
        j = 4 * i
        a = rgba[j + 3]
        if a:
            lum = (299 * rgba[j] + 587 * rgba[j + 1] + 114 * rgba[j + 2]) // 1000
            out[i] = (255 - lum) * a // 255
    return out


def naive_dark_only(ink: bytearray, cut: int = 128) -> bytearray:
    """失敗の見本：濃さが半分より濃い画素だけを「線」とみなし、ほかは紙にする。"""
    return bytearray(255 if v >= cut else 0 for v in ink)


def _runs(line, floor: int, sums: array, lens: array, idx: Sequence[int]) -> None:
    """1 本の行（か列）の中で、インキが続く所ごとに、濃さの合計（画素の数に直した太さ）と長さを書く。"""
    n, x = len(line), 0
    while x < n:
        if line[x] < floor:
            x += 1
            continue
        s, t = x, 0
        while x < n and line[x] >= floor:
            t += line[x]
            x += 1
        th, ln = t / 255.0, x - s
        for k in range(s, x):
            sums[idx[k]] = th
            lens[idx[k]] = ln


def thickness(ink: bytearray, w: int, h: int, floor: int = INK_FLOOR):
    """画素ごとに、横の太さ・縦の太さ（濃さの合計）と、横・縦に続く長さ。"""
    n = w * h
    hs, vs = array("f", bytes(4 * n)), array("f", bytes(4 * n))
    hl, vl = array("I", bytes(4 * n)), array("I", bytes(4 * n))
    for y in range(h):
        _runs(ink[y * w:(y + 1) * w], floor, hs, hl, range(y * w, (y + 1) * w))
    for x in range(w):
        _runs(ink[x::w], floor, vs, vl, range(x, n, w))
    return hs, vs, hl, vl


def thin_regions(ink: bytearray, w: int, h: int, limit_px: float, floor: int = INK_FLOOR) -> List[Region]:
    """太さが limit_px より細く、長い向きに LINE_MIN_LEN 以上続く画素を集め、つながった所ごとにまとめる。"""
    hs, vs, hl, vl = thickness(ink, w, h, floor)
    thin = bytearray(w * h)
    cross = max(4, math.ceil(3 * limit_px))                 # 細い線を横切ると、続く長さはこれより短い
    across = [0.0] * (w * h)
    for i in range(w * h):
        if ink[i] >= floor:
            th = min(hs[i] if hl[i] <= cross else 1e9, vs[i] if vl[i] <= cross else 1e9)
            if th < limit_px:                                # 横切る向きの濃さの合計が、細い線の太さ
                thin[i] = 1
                across[i] = th
    regions = []
    for start in range(w * h):
        if not thin[start]:
            continue
        thin[start] = 0
        q, pix = deque([start]), []
        while q:
            i = q.popleft()
            pix.append(i)
            y, x = divmod(i, w)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w:
                        j = yy * w + xx
                        if thin[j]:
                            thin[j] = 0
                            q.append(j)
        xs = [i % w for i in pix]
        ys = [i // w for i in pix]
        if max(max(xs) - min(xs), max(ys) - min(ys)) + 1 < LINE_MIN_LEN:
            continue
        ths = sorted(across[i] for i in pix)
        inks = sorted(ink[i] for i in pix)
        regions.append(Region((min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1), len(pix),
                              ths[len(ths) // 2], inks[len(inks) // 2] / 255.0))
    regions.sort(key=lambda r: (r.box[1], r.box[0]))
    return regions


def naive_is_k100(rgb: Sequence[int]) -> bool:
    """失敗の見本：RGB の真っ黒 (0,0,0) なら、印刷でも K100（墨 1 色）になると思いこむ。"""
    return tuple(rgb[:3]) == (0, 0, 0)


def black_kind(cmyk: Sequence[float]) -> Tuple[int, str]:
    """CMYK（0〜1）→ (使うインキの数, 説明)。"""
    c, m, y, k = cmyk
    used = [n for n, v in zip("CMYK", (c, m, y, k)) if v > INK_ON]
    vals = f"C {c * 100:.0f}%・M {m * 100:.0f}%・Y {y * 100:.0f}%・K {k * 100:.0f}%"
    if used == ["K"]:
        return 1, f"K だけ（{vals}）"
    return len(used), f"{len(used)} 色を重ねた色（{vals}）"


def text_items(texts: Sequence[TextInfo], ppi: float, min_pt: float,
               to_cmyk: Optional[Callable[[Sequence[int]], Sequence[float]]]) -> Tuple[List[str], List[TextInfo]]:
    """文字のレイヤーごとの行と、印をつける文字のレイヤー。"""
    lines, marks = [], []
    for t in texts:
        pt = px_to_pt(t.size_px, ppi)
        bad = []
        if pt < min_pt:
            bad.append(f"小さい（{pt:.1f}pt。目安 {min_pt:g}pt 以上）")
        dark = lightness(t.rgb) < DARK
        if dark and to_cmyk is not None:
            n, kind = black_kind(to_cmyk(t.rgb))
            if n >= 2 and pt < SMALL_BLACK_PT:
                bad.append(f"黒っぽい小さい文字が {kind}")
        mark = "×" if pt < min_pt else ("△" if bad else "○")
        rgb = "#%02X%02X%02X" % tuple(t.rgb)
        lines.append(f"{mark} 文字「{t.name}」{t.size_px:.0f}px＝{pt:.1f}pt・{rgb}" + (f"：{'・'.join(bad)}" if bad else ""))
        if bad:
            marks.append(t)
    return lines, marks


def line_items(regions: Sequence[Region], ppi: float, limit_pt: float) -> List[str]:
    if not regions:
        return [f"○ 細い線：{limit_pt:g}pt（{px_to_mm(pt_to_px(limit_pt, ppi), ppi):.2f}mm）より細い線は見つかりませんでした"]
    out = [f"△ 細い線：{limit_pt:g}pt（{px_to_mm(pt_to_px(limit_pt, ppi), ppi):.2f}mm）より細い所が {len(regions)} か所"]
    for r in regions[:MAX_REGIONS]:
        x, y, w, h = r.box
        out.append(f"  ・位置 {x},{y}（{w}×{h}）：太さ {px_to_mm(r.thick_px, ppi):.2f}mm（{px_to_pt(r.thick_px, ppi):.2f}pt）・濃さ {r.ink * 100:.0f}%")
    if len(regions) > MAX_REGIONS:
        out.append(f"  ・ほか {len(regions) - MAX_REGIONS} か所")
    return out


def profile_line(label: Optional[str]) -> str:
    if label is None:
        return "－ 黒の種類：CMYK のプロファイルが選ばれていないので、測っていません"
    return f"黒の種類は、プロファイル「{label[:60]}」で CMYK に直して見ました"
