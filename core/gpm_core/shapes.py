# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-23：シェイプ（角丸長方形・星・多角形・矢印）の形を、数式で点の並びにする（GIMP なしで動く部分）。

- 結果は GIMP のパスの点の並び（入りのハンドル・点・出のハンドル の組）。GIMP の側でベクターレイヤーにする
- 角の丸みは 4 分の 1 円を 3 次ベジェで近づける。ハンドルの長さは半径×0.5523（KAPPA）
- 星と多角形は、最初の頂点を真上（-90°）に置く
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

Point = Tuple[float, float]
Box = Tuple[float, float, float, float]          # x0, y0, x1, y1
SHAPES = ("rounded", "star", "polygon", "arrow")
LABELS = {"rounded": "角丸長方形", "star": "星", "polygon": "多角形", "arrow": "矢印"}
DIRECTIONS = ("right", "left", "up", "down")
DIR_LABELS = {"right": "右", "left": "左", "up": "上", "down": "下"}
KAPPA = 4 * (math.sqrt(2) - 1) / 3              # 0.5523：4 分の 1 円に近い 3 次ベジェのハンドル
MIN_POINTS, MAX_POINTS = 3, 100
MIN_SIDE, MAX_SIDE = 4, 20000


class ShapeError(ValueError):
    pass


def check_box(box: Box) -> Box:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
        raise ShapeError(f"形を入れる四角は、1 辺 {MIN_SIDE}〜{MAX_SIDE} 画素にしてください（いまは {w:g}×{h:g}）")
    return box


def check_int(name: str, v, lo: int, hi: int) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ShapeError(f"{name}は {lo}〜{hi} です")
    return v


def corner(p: Point) -> Tuple[Point, Point, Point]:
    """とがった角：ハンドルは点と同じ場所。"""
    return (p, p, p)


def flatten(trips) -> List[float]:
    out: List[float] = []
    for a, b, c in trips:
        out += [a[0], a[1], b[0], b[1], c[0], c[1]]
    return out


def rounded_rect(box: Box, radius_percent: int, kappa: float = KAPPA):
    """角丸長方形。半径は短い辺の radius_percent %（0〜50。50 で端が半円）。"""
    x0, y0, x1, y1 = check_box(box)
    check_int("角の丸み", radius_percent, 0, 50)
    r = min(x1 - x0, y1 - y0) * radius_percent / 100
    if r == 0:
        return [corner(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    k = r * kappa
    t = []
    # 時計まわり。各角に 2 点（辺の終わりと、次の辺の始まり）
    t.append(((x0 + r - k, y0), (x0 + r, y0), (x0 + r, y0)))
    t.append(((x1 - r, y0), (x1 - r, y0), (x1 - r + k, y0)))
    t.append(((x1, y0 + r - k), (x1, y0 + r), (x1, y0 + r)))
    t.append(((x1, y1 - r), (x1, y1 - r), (x1, y1 - r + k)))
    t.append(((x1 - r + k, y1), (x1 - r, y1), (x1 - r, y1)))
    t.append(((x0 + r, y1), (x0 + r, y1), (x0 + r - k, y1)))
    t.append(((x0, y1 - r + k), (x0, y1 - r), (x0, y1 - r)))
    t.append(((x0, y0 + r), (x0, y0 + r), (x0, y0 + r - k)))
    return t


def _ring(box: Box, n: int, ratios: Sequence[float], start_deg: float) -> List[Point]:
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    pts = []
    m = n * len(ratios)
    for i in range(m):
        a = math.radians(start_deg) + 2 * math.pi * i / m
        f = ratios[i % len(ratios)]
        pts.append((cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)))
    return pts


def polygon(box: Box, n: int, start_deg: float = -90.0):
    check_box(box)
    check_int("角の数", n, MIN_POINTS, MAX_POINTS)
    return [corner(p) for p in _ring(box, n, (1.0,), start_deg)]


def star(box: Box, n: int, inner_percent: int, start_deg: float = -90.0):
    """星。inner_percent は、へこんだ点の半径（外の点の半径の 10〜90 %）。"""
    check_box(box)
    check_int("星の先の数", n, MIN_POINTS, MAX_POINTS)
    check_int("へこみの深さ", inner_percent, 10, 90)
    return [corner(p) for p in _ring(box, n, (1.0, inner_percent / 100), start_deg)]


def arrow(box: Box, direction: str = "right", head_percent: int = 40, shaft_percent: int = 40):
    """矢印。head_percent は頭の長さ（全体の長さの %）、shaft_percent は軸の太さ（全体の太さの %）。"""
    x0, y0, x1, y1 = check_box(box)
    if direction not in DIRECTIONS:
        raise ShapeError(f"向きは {'・'.join(DIRECTIONS)} のどれかです")
    check_int("頭の長さ", head_percent, 10, 90)
    check_int("軸の太さ", shaft_percent, 10, 100)
    horiz = direction in ("right", "left")
    L, T = ((x1 - x0), (y1 - y0)) if horiz else ((y1 - y0), (x1 - x0))
    hl, st = L * head_percent / 100, T * shaft_percent / 100
    # 右向きの形を、長さ方向 u（0〜L）・太さ方向 v（0〜T）で作る
    uv = [(0, (T - st) / 2), (L - hl, (T - st) / 2), (L - hl, 0), (L, T / 2),
          (L - hl, T), (L - hl, (T + st) / 2), (0, (T + st) / 2)]
    pts = []
    for u, v in uv:
        if direction == "right":
            p = (x0 + u, y0 + v)
        elif direction == "left":
            p = (x1 - u, y0 + v)
        elif direction == "down":
            p = (x0 + v, y0 + u)
        else:
            p = (x0 + v, y1 - u)
        pts.append(p)
    return [corner(p) for p in pts]


def make(shape: str, box: Box, points: int = 5, radius_percent: int = 20, inner_percent: int = 50,
         direction: str = "right"):
    if shape == "rounded":
        return rounded_rect(box, radius_percent)
    if shape == "star":
        return star(box, points, inner_percent)
    if shape == "polygon":
        return polygon(box, points)
    if shape == "arrow":
        return arrow(box, direction)
    raise ShapeError(f"形は {'・'.join(SHAPES)} のどれかです")


def bezier(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    s = 1 - t
    return (s ** 3 * p0[0] + 3 * s * s * t * p1[0] + 3 * s * t * t * p2[0] + t ** 3 * p3[0],
            s ** 3 * p0[1] + 3 * s * s * t * p1[1] + 3 * s * t * t * p2[1] + t ** 3 * p3[1])


def arc_error(radius: float, kappa: float, steps: int = 200) -> float:
    """4 分の 1 円を、ハンドルの長さ radius×kappa の 3 次ベジェで描いたときの、円からのいちばん大きいずれ（画素）。"""
    r = radius
    p0, p1, p2, p3 = (r, 0.0), (r, r * kappa), (r * kappa, r), (0.0, r)
    return max(abs(math.hypot(*bezier(p0, p1, p2, p3, i / steps)) - r) for i in range(steps + 1))


def top_point(trips) -> Point:
    """いちばん上（y が小さい）の点。"""
    return min((b for _a, b, _c in trips), key=lambda p: (p[1], p[0]))


def describe(shape: str, box: Box, points: int = 5, direction: str = "right") -> str:
    w, h = box[2] - box[0], box[3] - box[1]
    extra = {"star": f"・先 {points} つ", "polygon": f"・角 {points} つ", "arrow": f"・{DIR_LABELS.get(direction, '?')}向き"}
    return f"{LABELS[shape]}{extra.get(shape, '')}（{w:g}×{h:g}）"
