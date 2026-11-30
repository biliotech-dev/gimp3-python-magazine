# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-37：書類の写真の影をならして白くする（四隅は自動では探さない・文字は読まない。GIMP なしで動く）。

- 周りより広い範囲の明るさで割り、影のむらをならして紙を白に近づける
- 四隅は探さない。台形の補正はしない（4-34 で立ててから使う）。文字は読まない
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
NOTE = ("結果は目安です。このツールは四隅を自動では探さず、文字も読みません。"
        "スキャンアプリにはなりません。深い影や、光の反射は残ることがあります。"
        "最後は、自分の目で確かめてください")


class DocWhiteError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise DocWhiteError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise DocWhiteError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_scan() -> None:
    raise DocWhiteError("このツールは、スキャンアプリではありません。四隅は自動では探さず、文字も読みません")


def naive_threshold(data: bytes, w: int, h: int, cut: int = 128) -> bytes:
    """失敗の見本：影をならさず、明るさだけで白と黒に分ける。"""
    check_size(w, h)
    if len(data) != w * h * 4:
        raise DocWhiteError("画素の数が合いません")
    out = bytearray(w * h * 4)
    for i in range(w * h):
        r, g, b, a = data[i * 4:i * 4 + 4]
        if a < 8:
            continue
        y = (r * 3 + g * 6 + b) // 10
        v = 255 if y >= cut else 0
        out[i * 4:i * 4 + 4] = bytes((v, v, v, 255))
    return bytes(out)


def _luma(r: int, g: int, b: int) -> int:
    return (r * 3 + g * 6 + b) // 10


def _integral(gray: List[int], w: int, h: int) -> List[int]:
    """(h+1)*(w+1) の積算。"""
    iw, ih = w + 1, h + 1
    s = [0] * (iw * ih)
    for y in range(h):
        row = 0
        base = (y + 1) * iw
        prev = y * iw
        for x in range(w):
            row += gray[y * w + x]
            s[base + x + 1] = s[prev + x + 1] + row
    return s


def _box_mean(s: List[int], w: int, h: int, x: int, y: int, rad: int) -> int:
    iw = w + 1
    x0 = max(0, x - rad)
    y0 = max(0, y - rad)
    x1 = min(w, x + rad + 1)
    y1 = min(h, y + rad + 1)
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        return 0
    total = s[y1 * iw + x1] - s[y0 * iw + x1] - s[y1 * iw + x0] + s[y0 * iw + x0]
    return total // area


def flatten(data: bytes, w: int, h: int, radius: int = 0) -> Tuple[bytes, int]:
    """局所の明るさで割り、紙を白に近づける。radius が 0 なら短い辺の 1/4（下限 4）。"""
    check_size(w, h)
    if len(data) != w * h * 4:
        raise DocWhiteError("画素の数が合いません")
    if radius == 0:
        radius = max(4, min(w, h) // 4)
    if not (1 <= radius <= 200):
        raise DocWhiteError("ならす範囲は 1〜200 画素にしてください")
    n = w * h
    gray = [0] * n
    opaque = 0
    for i in range(n):
        r, g, b, a = data[i * 4:i * 4 + 4]
        if a >= 8:
            gray[i] = _luma(r, g, b)
            opaque += 1
        else:
            gray[i] = 255
    if opaque == 0:
        raise DocWhiteError("不透明な画素がありません")
    integ = _integral(gray, w, h)
    out = bytearray(n * 4)
    # 紙に近づいた画素（明るさ 220 以上）の数
    paper = 0
    for y in range(h):
        for x in range(w):
            i = y * w + x
            a = data[i * 4 + 3]
            if a < 8:
                continue
            mean = max(1, _box_mean(integ, w, h, x, y, radius))
            r, g, b = data[i * 4], data[i * 4 + 1], data[i * 4 + 2]
            # 局所平均が紙だと仮定して、255 に近づける
            nr = min(255, (r * 255 + mean // 2) // mean)
            ng = min(255, (g * 255 + mean // 2) // mean)
            nb = min(255, (b * 255 + mean // 2) // mean)
            ly = _luma(nr, ng, nb)
            if ly >= 220:
                nr, ng, nb = 255, 255, 255
                paper += 1
            out[i * 4:i * 4 + 4] = bytes((nr, ng, nb, 255))
    return bytes(out), paper


def describe(paper: int) -> str:
    return f"紙に近づいた画素を {paper} 個にしました（四隅は探していない・文字は読んでいない）"
