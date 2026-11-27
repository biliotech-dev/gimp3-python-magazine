# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""遠近法に沿って貼る（core.perspective）。ステップ3-9 Vanishing Point。

- 貼りたいレイヤーの四隅を、写真の中の 4 点（パスで打つ）に合わせる射影変換（ホモグラフィ）
- 4 点は、打った順番に関係なく「左上・右上・右下・左下」に並べ直す
- GIMP の Item.transform_perspective は「左上・右上・左下・右下」の順で受ける（時計回りではない）
- ねじれた四角・へこんだ四角・つぶれた四角・画像から遠く離れた点は、変形の前に断る
- AI ではない手元の計算。ネットにつながない
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

from .safety import check_image_size

Point = Tuple[float, float]
MIN_AREA_RATIO = 0.001       # 四角の面積は、画像の 0.1% 以上
MIN_ANGLE = 10.0             # 角の大きさは 10 度以上（つぶれた四角を断る）


class PerspectiveError(ValueError):
    pass


def order_corners(pts: Sequence[Point]) -> List[Point]:
    """4 点を、画面で時計回りの「左上・右上・右下・左下」に並べる（打った順番は問わない）。

    左上は、4 点を囲む四角を正方形に引きのばしたとき、真ん中から見て左上の向き（−135°）にいちばん近い点。
    横長・縦長の四角を斜めに打っても、ポスターが 90 度回らない。ちょうど 45 度で決まらないときは、上の点を選ぶ。
    """
    if len(pts) != 4:
        raise PerspectiveError(f"点は 4 つ打ってください（いまは {len(pts)} 個）")
    for x, y in pts:
        if not (math.isfinite(x) and math.isfinite(y)):
            raise PerspectiveError("点の位置が数ではありません")
    cx = sum(p[0] for p in pts) / 4
    cy = sum(p[1] for p in pts) / 4
    ring = sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))   # y が下向きなので、画面で時計回り
    w = (max(p[0] for p in pts) - min(p[0] for p in pts)) or 1.0
    h = (max(p[1] for p in pts) - min(p[1] for p in pts)) or 1.0

    def off(p: Point) -> float:      # 左上の向きからの、角度のずれ（0〜π）
        a = math.atan2((p[1] - cy) / h, (p[0] - cx) / w)
        return abs((a + 0.75 * math.pi + math.pi) % (2 * math.pi) - math.pi)
    start = min(range(4), key=lambda i: (round(off(ring[i]), 9), ring[i][1]))
    return ring[start:] + ring[:start]


def cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def area(q: Sequence[Point]) -> float:
    return abs(sum(q[i][0] * q[(i + 1) % 4][1] - q[(i + 1) % 4][0] * q[i][1] for i in range(4))) / 2


def is_convex(q: Sequence[Point]) -> bool:
    """となりあう辺の外積が、全部同じ向きなら、へこみもねじれもない四角。"""
    s = [cross(q[i], q[(i + 1) % 4], q[(i + 2) % 4]) for i in range(4)]
    return all(v > 0 for v in s) or all(v < 0 for v in s)


def angles(q: Sequence[Point]) -> List[float]:
    out = []
    for i in range(4):
        p, a, b = q[i], q[i - 1], q[(i + 1) % 4]
        v1, v2 = (a[0] - p[0], a[1] - p[1]), (b[0] - p[0], b[1] - p[1])
        n = math.hypot(*v1) * math.hypot(*v2)
        out.append(math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / n)))) if n else 0.0)
    return out


def check_quad(q: Sequence[Point], img_w: int, img_h: int) -> None:
    """変形の前の確かめ。q は order_corners で並べたもの。"""
    for x, y in q:
        if not (-img_w <= x <= 2 * img_w and -img_h <= y <= 2 * img_h):
            raise PerspectiveError(f"点 ({x:g}, {y:g}) が、画像から離れすぎています（画像の幅・高さの 1 つ分まで）")
    if not is_convex(q):
        raise PerspectiveError("4 点がへこんだ四角か、ねじれた四角になっています。四角の角に打ってください")
    if area(q) < img_w * img_h * MIN_AREA_RATIO:
        raise PerspectiveError("4 点で囲む四角が小さすぎます")
    if min(angles(q)) < MIN_ANGLE:
        raise PerspectiveError(f"四角の角が {MIN_ANGLE:g} 度より小さく、つぶれています")
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    check_image_size(math.ceil(max(xs) - min(xs)) + 1, math.ceil(max(ys) - min(ys)) + 1)


def gimp_args(q: Sequence[Point]) -> Tuple[float, ...]:
    """transform_perspective に渡す順（左上・右上・左下・右下）。q は時計回りの 左上・右上・右下・左下。"""
    ul, ur, lr, ll = q
    return (*ul, *ur, *ll, *lr)


def solve(a: List[List[float]], b: List[float]) -> List[float]:
    """ガウスの消去法（部分ピボット）。"""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise PerspectiveError("4 点から変形を決められません（3 点が一直線など）")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [m[r][k] - f * m[c][k] for k in range(n + 1)]
    return [m[i][n] / m[i][i] for i in range(n)]


def homography(src: Sequence[Point], dst: Sequence[Point]) -> List[float]:
    """src の 4 点を dst の 4 点に移す 3×3 の行列（最後の 1 を除いた 8 つ）。"""
    a, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return solve(a, b)


def project(h: Sequence[float], x: float, y: float) -> Point:
    w = h[6] * x + h[7] * y + 1
    return ((h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w)


def rect(w: int, h: int) -> List[Point]:
    return [(0.0, 0.0), (float(w), 0.0), (float(w), float(h)), (0.0, float(h))]


def bbox_fit_error(q: Sequence[Point]) -> float:
    """失敗の見本：四角を囲む長方形に、拡大・縮小だけで合わせたときの、角のずれのいちばん大きい値（px）。"""
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    box = [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
    return max(math.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(q, box))
