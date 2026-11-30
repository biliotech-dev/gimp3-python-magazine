# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-11：指定した位置のまわりをゆがめる（顔を探すモデルは使わない）。

- 中心と移動量と半径は、使う人が数値で指定する。顔の特徴点は取らない
- 顔を探すモデルも、その場で取ることも、この部品ではしない
  （GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

from . import selectai as S

MAX_SIDE = S.MAX_SIDE
MAX_PIXELS = S.MAX_PIXELS
MAX_RADIUS = 200
MAX_SHIFT = 80
NOTE = ("結果は目安です。このツールは顔を探すモデルを動かしていません。"
        "指定した位置のまわりをゆがめただけです。最後は、自分の目で確かめてください")


class WarpPtsError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    S.check_size(w, h)


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない。"""
    S.refuse_real_model(path)


def _ensure(data: bytes, w: int, h: int, mask: Optional[bytes] = None) -> None:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise WarpPtsError("画素の列の長さが、幅と高さに合いません")
    if mask is not None and len(mask) != w * h:
        raise WarpPtsError("マスクの大きさが、画像に合いません")


def check_params(cx: float, cy: float, dx: float, dy: float, radius: float,
                 w: int, h: int) -> Tuple[float, float, float, float, float]:
    if not (0 <= cx < w and 0 <= cy < h):
        raise WarpPtsError("動かす中心が、画像の外です")
    if radius < 1 or radius > MAX_RADIUS:
        raise WarpPtsError(f"半径は 1〜{MAX_RADIUS} 画素にしてください")
    if math.hypot(dx, dy) < 0.5:
        raise WarpPtsError("動かす距離が 0 です")
    if math.hypot(dx, dy) > MAX_SHIFT:
        raise WarpPtsError(f"動かす距離は {MAX_SHIFT} 画素までです")
    return float(cx), float(cy), float(dx), float(dy), float(radius)


def naive_brightest(data: bytes, w: int, h: int) -> Tuple[int, int]:
    """失敗の見本：いちばん明るい画素を、顔の中心だと思う。"""
    _ensure(data, w, h)
    best = -1
    bx = by = 0
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            if data[i + 3] < 128:
                continue
            s = data[i] + data[i + 1] + data[i + 2]
            if s > best:
                best = s
                bx, by = x, y
    if best < 0:
        raise WarpPtsError("明るい画素がありません")
    return bx, by


def _sample(data: bytes, w: int, h: int, x: float, y: float) -> bytes:
    if x < 0 or y < 0 or x > w - 1 or y > h - 1:
        x = min(max(x, 0.0), w - 1.0)
        y = min(max(y, 0.0), h - 1.0)
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(x0 + 1, w - 1)
    y1 = min(y0 + 1, h - 1)
    fx, fy = x - x0, y - y0
    out = bytearray(4)
    for c in range(4):
        v00 = data[(y0 * w + x0) * 4 + c]
        v10 = data[(y0 * w + x1) * 4 + c]
        v01 = data[(y1 * w + x0) * 4 + c]
        v11 = data[(y1 * w + x1) * 4 + c]
        v0 = v00 * (1 - fx) + v10 * fx
        v1 = v01 * (1 - fx) + v11 * fx
        out[c] = int(v0 * (1 - fy) + v1 * fy + 0.5)
    return bytes(out)


def local_move(data: bytes, w: int, h: int, cx: float, cy: float,
               dx: float, dy: float, radius: float,
               mask: Optional[bytes] = None) -> bytes:
    """中心のまわりを、(dx, dy) だけ動かしてゆがめる（顔の認識ではない）。"""
    _ensure(data, w, h, mask)
    cx, cy, dx, dy, radius = check_params(cx, cy, dx, dy, radius, w, h)
    out = bytearray(data)
    r = radius
    # 逆写像は、動かした先を中心に見る。先の画素は、元の中心から色を取る
    tx, ty = cx + dx, cy + dy
    x0 = max(0, int(math.floor(tx - r)))
    x1 = min(w, int(math.ceil(tx + r)) + 1)
    y0 = max(0, int(math.floor(ty - r)))
    y1 = min(h, int(math.ceil(ty + r)) + 1)
    for y in range(y0, y1):
        for x in range(x0, x1):
            if mask is not None and mask[y * w + x] < 128:
                continue
            d = math.hypot(x - tx, y - ty)
            if d >= r:
                continue
            t = (1.0 - d / r) ** 2
            samp = _sample(data, w, h, x - dx * t, y - dy * t)
            i = (y * w + x) * 4
            out[i:i + 4] = samp
    return bytes(out)


def describe(cx: float, cy: float, dx: float, dy: float, radius: float) -> List[str]:
    return [
        f"指定した中心 {cx:.0f},{cy:.0f} を、{dx:.0f},{dy:.0f} だけ動かしてゆがめる（半径 {radius:.0f}）",
        NOTE,
    ]


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "MAX_RADIUS", "MAX_SHIFT", "NOTE", "WarpPtsError",
    "check_size", "refuse_real_model", "check_params", "naive_brightest",
    "local_move", "describe",
]
