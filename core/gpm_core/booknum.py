# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-39：ページに番号を打ち、見開きに並べる（印刷所の面付けそのものにはならない。GIMP なしで動く）。

- 各ページの下に、開始番号からの数字を画素で打つ（奇数は右下、偶数は左下）
- レイヤーの順に 2 枚ずつ横に並べる。右開き・16 ページの台などの印刷所の面付けはしない
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

MAX_PIXELS = 1_000_000
MAX_PAGES = 8
MIN_PAGES = 2
GUTTER = 2
# 5×7 の数字（1 が画素あり）
DIGITS = {
    "0": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("01110", "10001", "00001", "00110", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("01110", "10000", "11110", "10001", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "00100", "00100", "00100"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "10001", "01111", "00001", "01110"),
}
NOTE = ("結果は目安です。このツールは印刷所の面付けそのものではありません。"
        "ページに番号を打ち、レイヤーの順に 2 枚ずつ横に並べただけです。"
        "右開きの掛け合わせや、16 ページの台にはしません。最後は、自分の目で確かめてください")


class BookNumError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise BookNumError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise BookNumError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_printshop() -> None:
    raise BookNumError("このツールは、印刷所の面付けそのものにはなりません。ページに番号を打ち、見開きに並べるだけです")


def naive_same_number(pages: Sequence[Tuple[bytes, int, int]], number: int = 1) -> List[bytes]:
    """失敗の見本：どのページにも同じ番号を打つ。"""
    out = []
    for data, w, h in pages:
        check_size(w, h)
        out.append(_stamp(data, w, h, number, left=True))
    return out


def _glyph_size(text: str, scale: int) -> Tuple[int, int]:
    # 字の間に 1 列空ける
    w = len(text) * 5 * scale + (len(text) - 1) * scale
    h = 7 * scale
    return w, h


def _draw_text(out: bytearray, w: int, h: int, text: str, x: int, y: int, scale: int,
               rgb: Tuple[int, int, int] = (20, 20, 20)) -> None:
    r, g, b = rgb
    cx = x
    for ch in text:
        rows = DIGITS.get(ch)
        if rows is None:
            cx += 5 * scale + scale
            continue
        for gy, row in enumerate(rows):
            for gx, bit in enumerate(row):
                if bit != "1":
                    continue
                for dy in range(scale):
                    py = y + gy * scale + dy
                    if py < 0 or py >= h:
                        continue
                    for dx in range(scale):
                        px = cx + gx * scale + dx
                        if px < 0 or px >= w:
                            continue
                        i = (py * w + px) * 4
                        out[i:i + 4] = bytes((r, g, b, 255))
        cx += 5 * scale + scale


def _stamp(data: bytes, w: int, h: int, number: int, left: bool, scale: int = 0) -> bytes:
    if len(data) != w * h * 4:
        raise BookNumError("画素の数が合いません")
    if scale <= 0:
        scale = 2 if min(w, h) >= 28 else 1
    text = str(int(number))
    tw, th = _glyph_size(text, scale)
    margin = max(1, scale)
    if tw + 2 * margin > w or th + 2 * margin > h:
        raise BookNumError("ページが小さすぎて、番号を打てません")
    ox = margin if left else w - margin - tw
    oy = h - margin - th
    out = bytearray(data)
    _draw_text(out, w, h, text, ox, oy, scale)
    return bytes(out)


def stamp(pages: Sequence[Tuple[bytes, int, int]], start: int = 1) -> List[Tuple[bytes, int, int, int]]:
    """各ページに番号を打つ。戻り値は (画素, w, h, 番号)。"""
    n = len(pages)
    if n < MIN_PAGES or n > MAX_PAGES:
        raise BookNumError(f"ページは {MIN_PAGES}〜{MAX_PAGES} 枚にしてください")
    start = int(start)
    if start < 1 or start > 9000:
        raise BookNumError("開始の番号は 1〜9000 にしてください")
    w0 = h0 = None
    out: List[Tuple[bytes, int, int, int]] = []
    for i, (data, w, h) in enumerate(pages):
        check_size(w, h)
        if w0 is None:
            w0, h0 = w, h
        elif (w, h) != (w0, h0):
            raise BookNumError("ページの大きさを、すべて同じにしてください")
        num = start + i
        left = (num % 2 == 0)  # 偶数は左下、奇数は右下
        out.append((_stamp(data, w, h, num, left=left), w, h, num))
    return out


def spreads(pages: Sequence[Tuple[bytes, int, int, int]]) -> Tuple[bytes, int, int, int]:
    """番号を打ったページを、順に 2 枚ずつ横に並べ、縦に積む。"""
    if len(pages) < MIN_PAGES:
        raise BookNumError(f"ページは {MIN_PAGES}〜{MAX_PAGES} 枚にしてください")
    w, h = pages[0][1], pages[0][2]
    # 奇数枚のときは、最後の右を白く空ける
    n_spread = (len(pages) + 1) // 2
    sw = w * 2 + GUTTER
    sh = h * n_spread + GUTTER * (n_spread - 1)
    if sw * sh > MAX_PIXELS:
        raise BookNumError(f"見開きの画像が大きすぎます（{sw}×{sh}、{MAX_PIXELS:,} 画素まで）")
    out = bytearray(sw * sh * 4)
    # 背景は白
    for i in range(sw * sh):
        out[i * 4:i * 4 + 4] = bytes((255, 255, 255, 255))
    # 溝は薄い灰色
    for s in range(n_spread):
        gy0 = s * (h + GUTTER)
        for y in range(h):
            for gx in range(GUTTER):
                i = ((gy0 + y) * sw + w + gx) * 4
                out[i:i + 4] = bytes((220, 220, 220, 255))
        if s + 1 < n_spread:
            for x in range(sw):
                for gy in range(GUTTER):
                    i = ((gy0 + h + gy) * sw + x) * 4
                    out[i:i + 4] = bytes((220, 220, 220, 255))

    def blit(src: bytes, pw: int, ph: int, ox: int, oy: int) -> None:
        for y in range(ph):
            so = y * pw * 4
            do = ((oy + y) * sw + ox) * 4
            out[do:do + pw * 4] = src[so:so + pw * 4]

    for i, (data, pw, ph, _n) in enumerate(pages):
        s, side = divmod(i, 2)
        ox = 0 if side == 0 else w + GUTTER
        oy = s * (h + GUTTER)
        blit(data, pw, ph, ox, oy)
    return bytes(out), sw, sh, n_spread


def describe(n_pages: int, start: int, n_spread: int) -> str:
    last = start + n_pages - 1
    return (f"{n_pages} ページに {start}〜{last} を打ち、見開き {n_spread} 枚に並べました"
            "（印刷所の面付けそのものにはならない）")
