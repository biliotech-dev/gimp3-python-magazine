# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""スクリーンショットの注釈（core.platform）。標準ライブラリだけで動く。

ステップ2-1（スクリーンショットの注釈）で使う。

- パスの点（アンカー）を、打った順に取り出す
- 番号の丸を、画像からはみ出さない位置に置く
- 丸の色に対して、読みやすい文字の色（黒か白）を選ぶ
- 矢印の軸と、先の三角の点を計算する
- 大きさ・太さ・個数の上限を確かめる
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

MAX_MARKS = 99                      # 番号の丸は 1 回に 99 個まで
MAX_ARROWS = 20                     # 矢印は 1 回に 20 本まで
DIAMETER = (16, 200, 36)            # 番号の丸の直径（px）：最小・最大・最初の値
LINE_WIDTH = (1, 40, 4)             # 線の太さ（px）
START = (1, 99, 1)                  # 最初の番号
DIM = (10, 90, 50)                  # まわりを暗くする濃さ（%）
Point = Tuple[float, float]


def _in_range(name: str, value, lo, hi):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not lo <= value <= hi:
        raise ValueError(f"{name}は {lo}〜{hi} です")
    return value


def check_style(diameter: int, line_width: int, start: int, dim: int) -> None:
    _in_range("丸の直径", diameter, DIAMETER[0], DIAMETER[1])
    _in_range("線の太さ", line_width, LINE_WIDTH[0], LINE_WIDTH[1])
    _in_range("最初の番号", start, START[0], START[1])
    _in_range("暗くする濃さ", dim, DIM[0], DIM[1])


def anchors(controlpoints: Sequence[float]) -> List[Point]:
    """ベジエの点の並び（入りの手・点・出の手 を 1 組 6 個の数）から、点だけを取り出す。"""
    if len(controlpoints) % 6:
        raise ValueError("パスの点の並びが、決まりの形ではありません")
    return [(controlpoints[i + 2], controlpoints[i + 3]) for i in range(0, len(controlpoints), 6)]


def numbers_for(count: int, start: int) -> List[int]:
    """count 個の丸に振る番号。99 を超えるなら断る。"""
    if count < 1:
        raise ValueError("番号を置く点がありません。パスツールで点を打ってください")
    if count > MAX_MARKS or start + count - 1 > MAX_MARKS:
        raise ValueError(f"番号は {MAX_MARKS} までです（点が {count} 個、最初の番号が {start}）")
    return list(range(start, start + count))


def circle_box(x: float, y: float, diameter: int, width: int, height: int) -> Tuple[int, int]:
    """点 (x, y) を真ん中にした丸の左上。画像の外にはみ出すなら、内側へずらす。"""
    if diameter > width or diameter > height:
        raise ValueError("丸が画像より大きくなります。直径を小さくしてください")
    x0 = int(round(x - diameter / 2))
    y0 = int(round(y - diameter / 2))
    return min(max(0, x0), width - diameter), min(max(0, y0), height - diameter)


def _linear(c: int) -> float:
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb: Tuple[int, int, int]) -> float:
    """相対輝度（WCAG 2 の式）。0（黒）〜1（白）。"""
    r, g, b = (_linear(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(rgb1, rgb2) -> float:
    """コントラスト比（WCAG 2 の式）。1〜21。"""
    a, b = sorted((luminance(rgb1), luminance(rgb2)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def text_color_for(fill: Tuple[int, int, int]) -> Tuple[int, int, int]:
    """丸の色の上で、コントラスト比が大きいほう（黒か白）を返す。"""
    black, white = (0, 0, 0), (255, 255, 255)
    return black if contrast(fill, black) > contrast(fill, white) else white


def arrow_shape(points: Sequence[Point], line_width: int):
    """矢印の軸（折れ線）と、先の三角の 3 点を返す。先は最後の点にぴったり合わせる。

    先の三角の長さは、線の太さの 4 倍（12px 以上）。幅は長さの 0.6 倍の両側。
    軸は三角の根元で止める（太い線の端が、先からはみ出さないように）。
    """
    if len(points) < 2:
        raise ValueError("矢印には、点が 2 つ以上いります（始まりと先）")
    head = max(12.0, 4.0 * line_width)
    (x1, y1), (x2, y2) = points[-2], points[-1]
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= head:
        raise ValueError(f"最後の 2 点が近すぎます（{length:.0f}px）。矢印の先（{head:.0f}px）より長くしてください")
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    bx, by = x2 - ux * head, y2 - uy * head
    half = head * 0.6
    tri = [(x2, y2), (bx - uy * half, by + ux * half), (bx + uy * half, by - ux * half)]
    shaft = list(points[:-1]) + [(bx, by)]
    return shaft, tri


def frame_radius(w: int, h: int, line_width: int) -> int:
    """角丸の半径。短い辺の 1/4 まで、線の太さの 3 倍（6px 以上）。"""
    return int(min(max(6, 3 * line_width), min(w, h) / 4))
