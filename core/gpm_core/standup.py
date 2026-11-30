# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-34：4 点を指定して長方形に立てる（傾きを探すモデルは使わない。GIMP なしで動く）。

- 選んだ 4 点が、出力の長方形の四隅になるように画素を移す
- 直線を探して垂直を出すモデルは使わない。3-9（4 点へ貼る）とは逆向き
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from . import perspective as P
from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_SIDE = 4000
NOTE = ("結果は目安です。このツールは傾きを探すモデルを動かしていません。"
        "指定した 4 点が長方形の四隅になるように、画素を移しただけです。"
        "部屋の垂直を自動では出しません。最後は、自分の目で確かめてください")

Point = Tuple[float, float]


class StandUpError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise StandUpError("幅と高さは 1 画素以上にしてください")
    if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise StandUpError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE} まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_detect() -> None:
    raise StandUpError("このツールは、直線を探して垂直を出すモデルを使いません。4 点を指定して長方形に立てます")


def naive_crop(data: bytes, w: int, h: int, quad: Sequence[Point]) -> Tuple[bytes, int, int]:
    """失敗の見本：変形せず、4 点を囲む長方形を切り出す。"""
    check_size(w, h)
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    x0, y0 = int(math.floor(min(xs))), int(math.floor(min(ys)))
    x1, y1 = int(math.ceil(max(xs))), int(math.ceil(max(ys)))
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(w, x1), min(h, y1)
    nw, nh = max(1, x1 - x0), max(1, y1 - y0)
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        for x in range(nw):
            sx, sy = x0 + x, y0 + y
            out[(y * nw + x) * 4:(y * nw + x) * 4 + 4] = data[(sy * w + sx) * 4:(sy * w + sx) * 4 + 4]
    return bytes(out), nw, nh


def _as_quad(pts: Sequence[Point], img_w: int, img_h: int) -> List[Point]:
    try:
        q = P.order_corners(pts)
        P.check_quad(q, img_w, img_h)
    except P.PerspectiveError as e:
        raise StandUpError(str(e).replace("変形", "立てる")) from None
    return q


def dest_size(quad: Sequence[Point]) -> Tuple[int, int]:
    ul, ur, lr, ll = quad
    def dist(a: Point, b: Point) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])
    w = int(round((dist(ul, ur) + dist(ll, lr)) / 2))
    h = int(round((dist(ul, ll) + dist(ur, lr)) / 2))
    return check_size(max(1, w), max(1, h))


def _sample(data: bytes, w: int, h: int, x: float, y: float) -> bytes:
    if x < 0 or y < 0 or x > w - 1 or y > h - 1:
        return bytes((0, 0, 0, 0))
    x0, y0 = int(math.floor(x)), int(math.floor(y))
    x1, y1 = min(w - 1, x0 + 1), min(h - 1, y0 + 1)
    tx, ty = x - x0, y - y0

    def at(xx: int, yy: int) -> Tuple[int, int, int, int]:
        i = (yy * w + xx) * 4
        return data[i], data[i + 1], data[i + 2], data[i + 3]

    c00, c10, c01, c11 = at(x0, y0), at(x1, y0), at(x0, y1), at(x1, y1)
    out = []
    for k in range(4):
        top = c00[k] * (1 - tx) + c10[k] * tx
        bot = c01[k] * (1 - tx) + c11[k] * tx
        out.append(int(round(top * (1 - ty) + bot * ty)))
    return bytes(out)


def warp(data: bytes, w: int, h: int, pts: Sequence[Point]) -> Tuple[bytes, int, int]:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise StandUpError("画素の数が合いません")
    q = _as_quad(pts, w, h)
    ow, oh = dest_size(q)
    # 出力の長方形の点を、元の 4 点へ移す
    try:
        H = P.homography(P.rect(ow, oh), q)
    except P.PerspectiveError as e:
        raise StandUpError(str(e).replace("変形", "立てる")) from None
    out = bytearray(ow * oh * 4)
    for y in range(oh):
        for x in range(ow):
            sx, sy = P.project(H, x + 0.5, y + 0.5)
            out[(y * ow + x) * 4:(y * ow + x) * 4 + 4] = _sample(data, w, h, sx, sy)
    return bytes(out), ow, oh


def describe(ow: int, oh: int) -> str:
    return f"4 点を {ow}×{oh} の長方形に立てます（傾きを探すモデルは使わない）"
