# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ワープテキスト（core.warptext）。ステップ3-21。GIMP なしで動く。

- 文字の形（パス）の点を、数式で動かして曲げる。形は アーチ・円弧・旗・ふくらみ の 4 つ
- GIMP のパスの点は「入りのハンドル・点・出のハンドル」の 3 つずつ。点だけを動かすと、
  長いまっすぐな辺は、まっすぐのまま残る。だから先に、辺を短く切ってから動かす
- 円弧は、横の位置を角度に、縦の位置を半径にする（縦の線が、扇のように開く）
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

STYLES = ("arch", "arc", "flag", "bulge")
LABELS = {"arch": "アーチ", "arc": "円弧", "flag": "旗", "bulge": "ふくらみ"}
MAX_BEND = 100
MAX_ANCHORS = 200_000          # 切ったあとの点の数の上限（大きな文字を細かく切りすぎない）
STEP = 6.0                     # 辺をこの長さ（画素）より短く切る

Point = Tuple[float, float]
Box = Tuple[float, float, float, float]


class WarpError(ValueError):
    pass


def check_bend(bend) -> float:
    if isinstance(bend, bool) or not isinstance(bend, (int, float)) or not -MAX_BEND <= bend <= MAX_BEND:
        raise WarpError(f"曲げる強さは -{MAX_BEND}〜{MAX_BEND} にしてください")
    return bend / 100.0


def triplets(flat: Sequence[float]) -> List[Tuple[Point, Point, Point]]:
    """GIMP の点の並び（x, y を平らに並べたもの）を、（入り, 点, 出）の組にする。"""
    if len(flat) % 6:
        raise WarpError("パスの点の数が合いません")
    pts = [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]
    return [(pts[i], pts[i + 1], pts[i + 2]) for i in range(0, len(pts), 3)]


def flatten(trips) -> List[float]:
    out: List[float] = []
    for t in trips:
        for p in t:
            out += [p[0], p[1]]
    return out


def _lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _split(p0, p1, p2, p3, t):
    """3 次ベジェを t で 2 つに分ける（de Casteljau）。"""
    a, b, c = _lerp(p0, p1, t), _lerp(p1, p2, t), _lerp(p2, p3, t)
    d, e = _lerp(a, b, t), _lerp(b, c, t)
    m = _lerp(d, e, t)
    return (p0, a, d, m), (m, e, c, p3)


def subdivide(trips, closed: bool, step: float = STEP):
    """辺を step 画素より短く切る。形は変えない（点が増えるだけ）。"""
    n = len(trips)
    if n == 0:
        return []
    out = [list(trips[0])]
    segs = n if closed else n - 1
    for i in range(segs):
        a, b = trips[i], trips[(i + 1) % n]
        p0, p1, p2, p3 = a[1], a[2], b[0], b[1]
        length = math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3)     # 長さの上限
        k = max(1, min(64, math.ceil(length / step)))
        cur = (p0, p1, p2, p3)
        for j in range(k, 1, -1):                       # 残りを 1/j ずつ切る
            left, cur = _split(*cur, 1.0 / j)
            out[-1][2] = left[1]
            out.append([left[2], left[3], cur[1]])
        out[-1][2] = cur[1]
        if closed and i == segs - 1:
            out[0][0] = cur[2]
        else:
            out.append([cur[2], cur[3], b[2]])
    return [tuple(t) for t in out]


def warp_point(p: Point, box: Box, style: str, bend: float) -> Point:
    x0, y0, x1, y1 = box
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    x, y = p
    u = (x - x0) / w
    if style == "arch":                                  # 真ん中を持ち上げる（縦の線は縦のまま）
        return (x, y - bend * h * math.sin(math.pi * u))
    if style == "flag":                                  # 波 1 つぶん
        return (x, y - bend * h * 0.5 * math.sin(2 * math.pi * u))
    if style == "bulge":                                 # 真ん中を上下にふくらませる
        cy = (y0 + y1) / 2
        return (x, cy + (y - cy) * (1 + bend * math.sin(math.pi * u)))
    if style == "arc":                                   # 横を角度に、縦を半径に（下の線の長さはそのまま）
        if abs(bend) < 1e-3:
            return p
        sweep = bend * math.pi                           # 100 で半円（180°）
        r0 = w / abs(sweep)
        cx = (x0 + x1) / 2
        theta = (u - 0.5) * abs(sweep)
        if bend > 0:                                     # 上に向かって曲がる（中心は下）
            cyc, r = y1 + r0, r0 + (y1 - y)
            return (cx + r * math.sin(theta), cyc - r * math.cos(theta))
        cyc, r = y0 - r0, r0 + (y - y0)                  # 下に向かって曲がる（中心は上）
        return (cx + r * math.sin(theta), cyc + r * math.cos(theta))
    raise WarpError(f"形は {'・'.join(STYLES)} のどれかです")


def bbox(strokes) -> Box:
    xs = [p[0] for trips, _c in strokes for t in trips for p in t]
    ys = [p[1] for trips, _c in strokes for t in trips for p in t]
    if not xs:
        raise WarpError("文字の形がありません（空の文字です）")
    return (min(xs), min(ys), max(xs), max(ys))


def warp_strokes(strokes, style: str, bend_percent, step: float = STEP):
    """strokes：[(triplets, closed)]。戻り値：（曲げた strokes, 曲げる前の箱, 曲げたあとの箱）"""
    if style not in STYLES:
        raise WarpError(f"形は {'・'.join(STYLES)} のどれかです")
    bend = check_bend(bend_percent)
    box = bbox(strokes)
    out, total = [], 0
    for trips, closed in strokes:
        fine = subdivide(trips, closed, step)
        total += len(fine)
        if total > MAX_ANCHORS:
            raise WarpError(f"文字の形が細かすぎます（点が {MAX_ANCHORS:,} を超えます）。文字を小さくするか、分けてください")
        out.append(([tuple(warp_point(p, box, style, bend) for p in t) for t in fine], closed))
    return out, box, bbox(out)


def describe(style: str, bend_percent) -> str:
    return f"ワープテキスト（{LABELS[style]}・強さ {bend_percent}）"
