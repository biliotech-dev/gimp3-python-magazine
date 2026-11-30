# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-19：カラールックアップ（3D LUT の .cube を読んで、色を置きかえる）。GIMP なしで動く。

- .cube（Adobe の Cube LUT Specification 1.0 の形）を、決まりどおりに全部確かめてから読む
- 色は R'G'B'（sRGB の、ガンマのかかった 0〜1）として LUT に入れる。決まり（7.1）どおり、四面体（となりの 4 点のまぜ合わせ）で補う
- 画像の中の「同じ色」は 1 回だけ計算して、表で置きかえる
- 1D の LUT・LUT の書き出しはしない
"""
import math
import os
import re
import stat
from array import array
from collections import Counter
from typing import Dict, List, NamedTuple, Tuple

from . import safety

MAX_FILE_BYTES = 16 * 1024 * 1024        # 65 段の .cube でも 10MB ほど
MAX_SIZE = 65                            # LUT_3D_SIZE の上限（よく使うのは 17・33・65）
MIN_SIZE = 2
MAX_PIXELS = 25_000_000
MAX_COLORS = 2_000_000                   # 計算する色の数の上限（写真でも、たいていこれより少ない）
MAX_TITLE = 200
MAX_LINE_BYTES = 250                     # 決まりの 5.3 節：1 行は 250 バイトまで
MAX_ABS = 1e37                           # 決まりの 5.4 節：±1e+37 まで（32 ビットの浮動小数点の範囲）
_NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_TEXT_CHARS = re.compile(r"[\x20-\x7e\t]*")     # 決まりの 4 節：英数字と記号（0x20〜0x7E）とタブだけ


class CubeError(ValueError):
    pass


class Cube(NamedTuple):
    title: str
    size: int
    dmin: Tuple[float, float, float]
    dmax: Tuple[float, float, float]
    r: List[float]                       # 平らに並べた表（赤がいちばん速く変わる順）
    g: List[float]
    b: List[float]
    clipped: int                         # 0〜1 の外の値の数（使うときは 0〜1 に切る）


def read_file(path) -> Cube:
    """選んだファイルを 1 回だけ開いて、開いたものを確かめてから読む。

    - リンクは開かない（O_NOFOLLOW）。パイプでも止まらないように O_NONBLOCK で開く
    - 確かめる（fstat）のも読むのも、同じ開いたファイル。確かめてから開くまでの間に入れかえられない
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as e:
        if os.path.islink(path):
            raise CubeError("リンクのファイルは読みません。元のファイルを選んでください") from None
        raise CubeError(f"ファイルを開けません（{e.strerror}）") from None
    try:
        st = os.fstat(fd)                                # 開いたものを確かめる
        if not stat.S_ISREG(st.st_mode):
            raise CubeError("ふつうのファイルを選んでください（.cube）")
        if st.st_size > MAX_FILE_BYTES:
            raise CubeError(f"ファイルが大きすぎます（{st.st_size:,} バイト。{MAX_FILE_BYTES // 1024 // 1024}MB まで）")
        chunks, total = [], 0
        while total <= MAX_FILE_BYTES:                   # 同じ開いたものから読む
            chunk = os.read(fd, min(1 << 20, MAX_FILE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    if len(data) > MAX_FILE_BYTES:
        raise CubeError("ファイルが大きすぎます")
    return parse(data)


def _floats(words: List[str], n: int, line_no: int) -> Tuple[float, ...]:
    if len(words) != n:
        raise CubeError(f"{line_no} 行め：数が {n} つではありません")
    if any(len(w) > 40 for w in words):
        raise CubeError(f"{line_no} 行め：数が長すぎます")
    if any(w.lower().lstrip("+-") in ("nan", "inf", "infinity") for w in words):
        raise CubeError(f"{line_no} 行め：NaN・Infinity は使えません")
    if not all(_NUMBER.fullmatch(w) for w in words):            # 0〜9 の数字と . e E + - だけ（0_0・١٧ は断る）
        raise CubeError(f"{line_no} 行め：数として読めません（決まりの数の書き方ではありません）")
    vals = tuple(float(w) for w in words)
    if not all(math.isfinite(v) and abs(v) <= MAX_ABS for v in vals):
        raise CubeError(f"{line_no} 行め：数が大きすぎます（±1e+37 まで）")
    return vals


def parse(data: bytes) -> Cube:
    if b"\0" in data:
        raise CubeError("文字のファイルではありません（NUL が入っています）")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CubeError("UTF-8 の文字のファイルではありません") from None
    title, size = "", 0
    dmin, dmax = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    seen = set()
    r: List[float] = []
    g: List[float] = []
    b: List[float] = []
    clipped = 0
    if "\r" in text and "\n" not in text:
        raise CubeError("CR だけの改行は使えません（LF か CRLF にしてください）")
    for no, raw in enumerate(text.split("\n"), 1):          # 区切りは改行だけ（CRLF の CR は外す。CR だけの区切りは断る）
        if raw.endswith("\r"):
            raw = raw[:-1]
        if "\r" in raw:
            raise CubeError(f"{no} 行め：行の中に CR があります（改行は LF か CRLF にしてください）")
        if len(raw) > MAX_LINE_BYTES:
            raise CubeError(f"{no} 行め：1 行が長すぎます（{MAX_LINE_BYTES} バイトまで）")
        if not _TEXT_CHARS.fullmatch(raw):
            raise CubeError(f"{no} 行め：英数字と記号でない文字があります（決まりでは、題名やコメントも英数字と記号だけ）")
        line = raw.strip(" \t")
        if not line or line.startswith("#"):
            continue
        words = line.split()
        key = words[0]
        if key[0].isalpha() and key.isupper():           # 項目の名前は大文字（nan・inf は数の行として確かめる）
            if r:
                raise CubeError(f"{no} 行め：色の数のあとに「{key[:20]}」があります")
            if key in seen:
                raise CubeError(f"{no} 行め：{key[:20]} が 2 回あります")
            seen.add(key)
            if key == "TITLE":
                t = line[5:].strip()
                if len(t) < 2 or t[0] != '"' or t[-1] != '"' or '"' in t[1:-1]:
                    raise CubeError(f"{no} 行め：TITLE は \"\" で囲んでください")
                title = t[1:-1][:MAX_TITLE]
            elif key == "LUT_3D_SIZE":
                if len(words) != 2 or not re.fullmatch(r"[0-9]{1,4}", words[1]):
                    raise CubeError(f"{no} 行め：LUT_3D_SIZE の数が読めません")
                size = int(words[1])
                if not MIN_SIZE <= size <= MAX_SIZE:
                    raise CubeError(f"LUT_3D_SIZE は {MIN_SIZE}〜{MAX_SIZE} にしてください（いま {size}）")
            elif key == "LUT_1D_SIZE":
                raise CubeError("1D の LUT（LUT_1D_SIZE）は、このツールでは使いません。3D の LUT を選んでください")
            elif key == "DOMAIN_MIN":
                dmin = _floats(words[1:], 3, no)
            elif key == "DOMAIN_MAX":
                dmax = _floats(words[1:], 3, no)
            else:
                raise CubeError(f"{no} 行め：知らない項目です（{key[:20]}）")
            continue
        if not size:
            raise CubeError(f"{no} 行め：LUT_3D_SIZE より前に色の数があります")
        if len(r) >= size ** 3:
            raise CubeError(f"色の数が多すぎます（{size}×{size}×{size}＝{size ** 3:,} 行のはず）")
        vr, vg, vb = _floats(words, 3, no)
        for v in (vr, vg, vb):
            if v < 0.0 or v > 1.0:
                clipped += 1
        r.append(vr)
        g.append(vg)
        b.append(vb)
    if not size:
        raise CubeError("LUT_3D_SIZE がありません")
    if len(r) != size ** 3:
        raise CubeError(f"色の数が足りません（{len(r):,} 行。{size ** 3:,} 行のはず）")
    if any(lo >= hi for lo, hi in zip(dmin, dmax)):
        raise CubeError("DOMAIN_MIN は DOMAIN_MAX より小さくしてください")
    return Cube(title, size, dmin, dmax, r, g, b, clipped)


def check_pixels(w: int, h: int) -> None:
    if w * h > MAX_PIXELS:
        raise CubeError(f"レイヤーが大きすぎます（{w}×{h}。{MAX_PIXELS // 10_000:,} 万画素まで）")


def _axis(cube: Cube, ch: int) -> Tuple[List[int], List[float]]:
    """0〜255 の値 → LUT の格子の番号と、となりとのあいだの割合。"""
    n = cube.size - 1
    lo, hi = cube.dmin[ch], cube.dmax[ch]
    idx, frac = [], []
    for v in range(256):
        x = (v / 255 - lo) / (hi - lo) * n
        x = min(max(x, 0.0), float(n))
        i = min(int(x), n - 1)
        idx.append(i)
        frac.append(x - i)
    return idx, frac


def _u8(v: float) -> int:
    return 0 if v <= 0 else 255 if v >= 1 else int(v * 255 + 0.5)


def lookup_fn(cube: Cube):
    """(r, g, b) の 0〜255 → LUT を通した (r, g, b)。四面体で補う。"""
    s = cube.size
    s2 = s * s
    ax = [_axis(cube, c) for c in range(3)]
    tabs = (cube.r, cube.g, cube.b)

    def f(rgb):
        ir, fr = ax[0][0][rgb[0]], ax[0][1][rgb[0]]
        ig, fg = ax[1][0][rgb[1]], ax[1][1][rgb[1]]
        ib, fb = ax[2][0][rgb[2]], ax[2][1][rgb[2]]
        base = ir + ig * s + ib * s2                     # 赤がいちばん速く変わる並び
        out = []
        for t in tabs:                                   # 四面体で補う（.cube の決まりが前提にしているまぜ方）
            c000 = t[base]
            c111 = t[base + 1 + s + s2]
            if fr > fg:
                if fg > fb:
                    c1, c2 = t[base + 1], t[base + 1 + s]
                    v = c000 + fr * (c1 - c000) + fg * (c2 - c1) + fb * (c111 - c2)
                elif fr > fb:
                    c1, c2 = t[base + 1], t[base + 1 + s2]
                    v = c000 + fr * (c1 - c000) + fb * (c2 - c1) + fg * (c111 - c2)
                else:
                    c1, c2 = t[base + s2], t[base + 1 + s2]
                    v = c000 + fb * (c1 - c000) + fr * (c2 - c1) + fg * (c111 - c2)
            else:
                if fb > fg:
                    c1, c2 = t[base + s2], t[base + s + s2]
                    v = c000 + fb * (c1 - c000) + fg * (c2 - c1) + fr * (c111 - c2)
                elif fb > fr:
                    c1, c2 = t[base + s], t[base + s + s2]
                    v = c000 + fg * (c1 - c000) + fb * (c2 - c1) + fr * (c111 - c2)
                else:
                    c1, c2 = t[base + s], t[base + 1 + s]
                    v = c000 + fg * (c1 - c000) + fr * (c2 - c1) + fb * (c111 - c2)
            out.append(_u8(v))
        return tuple(out)
    return f


def apply(pixels: array, cube: Cube) -> Tuple[array, int]:
    """R'G'B'A u8 を 4 バイトずつの整数にした画素（R がいちばん下のバイト）。戻り値：（新しい画素, 計算した色の数）。透明さはそのまま。"""
    colors = Counter(pixels)                             # 数えるのは C の中なので速い
    if len(colors) > MAX_COLORS:
        raise CubeError(f"色の数が多すぎます（{len(colors):,} 色。{MAX_COLORS:,} 色まで）")
    f = lookup_fn(cube)
    table: Dict[int, int] = {}
    for v in colors:
        r, g, b = f((v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF))
        table[v] = r | g << 8 | b << 16 | (v & 0xFF000000)
    return array("I", map(table.__getitem__, pixels)), len(colors)


def describe(cube: Cube) -> str:
    title = safety.clean_text(cube.title, "?")
    t = f"「{title}」" if title else "（名前なし）"
    return f"LUT {t}：{cube.size}×{cube.size}×{cube.size}"


def clip_note(cube: Cube) -> str:
    """範囲の外の値があるときの注意（1 行で出す）。なければ空。"""
    return f"表の中の 0〜1 の外の値 {cube.clipped:,} 個は、0〜1 に切って使いました" if cube.clipped else ""


def identity_text(size: int, title: str = "identity") -> str:
    """何も変えない LUT（テストと、自分の LUT と比べるとき用）。"""
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}"]
    n = size - 1
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append(f"{r / n:.6f} {g / n:.6f} {b / n:.6f}")
    return "\n".join(lines) + "\n"
