# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-28：ふちをたどってパスにする（トレースのモデルは使わない。GIMP なしで動く）。

- 不透明な画素の外側のふちを、4 近傍でたどって多角形にする
- potrace や vtracer などのトレースのツールは使わない。完全なベクターにはならない
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import pathbool as P
from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_POINTS = P.MAX_POINTS
Point = Tuple[float, float]

NOTE = ("結果は目安です。このツールはトレースのモデルを動かしていません。"
        "不透明な画素のふちを、たどって多角形にしただけです。"
        "完全なベクターにはなりません。最後は、自分の目で確かめてください")


class EdgeTraceError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    try:
        return P.check_size(w, h)
    except P.PathBoolError as e:
        raise EdgeTraceError(str(e)) from None


def refuse_real_model(path: Optional[str] = None) -> None:
    """トレースのモデルは使わない。"""
    S.refuse_real_model(path)


def refuse_lib() -> None:
    raise EdgeTraceError("このツールは、potrace や vtracer などのトレースのツールを使いません。ふちをたどるだけです")


def naive_box(w: int, h: int) -> List[Point]:
    """失敗の見本：中の形を見ず、キャンバスの四角を返す。"""
    return [(0.0, 0.0), (float(w - 1), 0.0), (float(w - 1), float(h - 1)), (0.0, float(h - 1))]


def mask_opaque(data: bytes, w: int, h: int) -> bytearray:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise EdgeTraceError("画素の数が合いません")
    mask = bytearray(w * h)
    for i in range(w * h):
        if data[i * 4 + 3] >= 128:
            mask[i] = 1
    if not any(mask):
        raise EdgeTraceError("不透明な画素がありません。ふちをたどれません")
    return mask


def trace(data: bytes, w: int, h: int) -> List[Point]:
    mask = mask_opaque(data, w, h)
    try:
        return P._trace(mask, w, h)
    except P.PathBoolError as e:
        raise EdgeTraceError(str(e).replace("演算の結果が空です", "不透明な画素のふちをたどれませんでした")
                             if "空" in str(e) else str(e)) from None


def outline_rgba(poly: Sequence[Point], w: int, h: int) -> bytes:
    """見本用：多角形の辺を暗い線で描く。"""
    check_size(w, h)
    if len(poly) < 3:
        raise EdgeTraceError("点が足りません")
    buf = bytearray(w * h * 4)
    ink = (40, 40, 40)

    def put(x, y):
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 4
            buf[i:i + 4] = bytes((ink[0], ink[1], ink[2], 255))

    pts = list(poly) + [poly[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx - dy
        x, y = x0, y0
        for _ in range(dx + dy + 1):
            put(x, y)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
    return bytes(buf)


def describe(poly: Sequence[Point], w: int, h: int) -> str:
    return f"ふちをたどって {len(poly)} 点のパスにしました（{w}×{h}）。完全なベクターにはならない"
