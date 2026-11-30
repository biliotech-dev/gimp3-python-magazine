# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-12・4-14：手で渡した高さ（または直線の坂）から、光やぼかしを決める。

- 深さや法線を推定するモデルは使わない。ネットの場所からも取らない
  （GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
- 高さは、手元の灰色のレイヤーか、直線の坂だけを使う
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_SIDE = S.MAX_SIDE
MAX_PIXELS = S.MAX_PIXELS
MAX_BLUR = 12
NOTE_LIGHT = ("結果は目安です。このツールは深さのモデルを動かしていません。"
              "渡された高さ（または直線の坂）から、光の向きを掛けただけです。最後は、自分の目で確かめてください")
NOTE_BLUR = ("結果は目安です。このツールは深さのモデルを動かしていません。"
             "カメラのレンズそのものでもありません。深さに応じてぼかしただけです。最後は、自分の目で確かめてください")


class DepthUseError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    S.check_size(w, h)


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない。"""
    S.refuse_real_model(path)


def check_local_file(path, label: str = "高さの画像") -> Path:
    return S.check_local_file(path, label)


def _ensure(data: bytes, w: int, h: int, ch: int = 4) -> None:
    check_size(w, h)
    if len(data) != w * h * ch:
        raise DepthUseError("画素の列の長さが、幅と高さに合いません")


def height_from_gray(data: bytes, w: int, h: int) -> bytes:
    """RGBA（または灰色）の明るさを、高さ 0〜255 にする。"""
    if len(data) == w * h:
        _ensure(data, w, h, 1)
        return bytes(data)
    _ensure(data, w, h, 4)
    out = bytearray(w * h)
    for i in range(w * h):
        j = i * 4
        out[i] = (data[j] * 77 + data[j + 1] * 150 + data[j + 2] * 29) // 256
    return bytes(out)


def linear_height(w: int, h: int, x0: int, y0: int, x1: int, y1: int) -> bytes:
    """(x0,y0) を 0、(x1,y1) を 255 とする直線の坂。"""
    check_size(w, h)
    dx, dy = x1 - x0, y1 - y0
    den = dx * dx + dy * dy
    if den == 0:
        raise DepthUseError("坂の始点と終点が同じです")
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            t = ((x - x0) * dx + (y - y0) * dy) / den
            out[y * w + x] = int(min(1.0, max(0.0, t)) * 255 + 0.5)
    return bytes(out)


def bump_height(w: int, h: int, cx: int, cy: int, radius: int) -> bytes:
    """テスト用：円の中心ほど高い、小山。"""
    check_size(w, h)
    if radius < 1:
        raise DepthUseError("小山の半径が小さすぎます")
    out = bytearray(w * h)
    r = float(radius)
    for y in range(h):
        for x in range(w):
            d = math.hypot(x - cx, y - cy)
            out[y * w + x] = int(max(0.0, 1.0 - d / r) * 255 + 0.5)
    return bytes(out)


def light_vector(azimuth_deg: float, elevation_deg: float) -> Tuple[float, float, float]:
    """方位角 0 は右から、90 は下から。仰角 0 は横、90 は真上。"""
    if not -360 <= float(azimuth_deg) <= 360:
        raise DepthUseError("光の方位角は -360〜360 にしてください")
    if not 0 <= float(elevation_deg) <= 90:
        raise DepthUseError("光の仰角は 0〜90 にしてください")
    az = math.radians(float(azimuth_deg))
    el = math.radians(float(elevation_deg))
    return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))


def shade(data: bytes, w: int, h: int, height: bytes,
          azimuth: float, elevation: float,
          ambient: float = 0.35, strength: float = 0.65) -> bytes:
    """高さから法線を粗く取り、光の向きを掛ける（深さの推定ではない）。"""
    _ensure(data, w, h)
    if len(height) != w * h:
        raise DepthUseError("高さの大きさが、画像に合いません")
    if not 0 <= ambient <= 1 or not 0 <= strength <= 1:
        raise DepthUseError("環境光と強さは 0〜1 にしてください")
    lx, ly, lz = light_vector(azimuth, elevation)
    # 高さの差から、粗い法線（右と下の隣）
    out = bytearray(data)
    scale = 1.0 / 32.0
    for y in range(h):
        for x in range(w):
            i = y * w + x
            h00 = height[i]
            hx = height[i + 1] if x + 1 < w else h00
            hy = height[i + w] if y + 1 < h else h00
            nx = -(hx - h00) * scale
            ny = -(hy - h00) * scale
            nz = 1.0
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            ndot = (nx * lx + ny * ly + nz * lz) / nlen
            lit = ambient + strength * max(0.0, ndot)
            j = i * 4
            for c in range(3):
                out[j + c] = int(min(255, data[j + c] * lit + 0.5))
    return bytes(out)


def naive_flat_light(data: bytes, w: int, h: int, add: int = 40) -> bytes:
    """失敗の見本：向きを見ず、全面に同じ明るさを足す。"""
    _ensure(data, w, h)
    out = bytearray(data)
    for i in range(0, len(out), 4):
        for c in range(3):
            out[i + c] = min(255, out[i + c] + int(add))
    return bytes(out)


def check_blur(min_r: int, max_r: int) -> Tuple[int, int]:
    a, b = int(min_r), int(max_r)
    if not 0 <= a <= MAX_BLUR or not 0 <= b <= MAX_BLUR:
        raise DepthUseError(f"ぼかしの半径は 0〜{MAX_BLUR} にしてください")
    if b < a:
        raise DepthUseError("いちばん遠いぼかしは、いちばん近いぼかし以上にしてください")
    if b == 0:
        raise DepthUseError("ぼかしの半径が 0 です")
    return a, b


def _box_blur(data: bytes, w: int, h: int, radius: int) -> bytes:
    if radius <= 0:
        return bytes(data)
    # 分離ボックス（横→縦）。はみ出しは端の色
    def pass1d(src: bytes, w: int, h: int, r: int, horizontal: bool) -> bytes:
        out = bytearray(src)
        if horizontal:
            for y in range(h):
                for x in range(w):
                    acc = [0, 0, 0, 0]
                    n = 0
                    for k in range(-r, r + 1):
                        xx = min(max(x + k, 0), w - 1)
                        j = (y * w + xx) * 4
                        for c in range(4):
                            acc[c] += src[j + c]
                        n += 1
                    i = (y * w + x) * 4
                    for c in range(4):
                        out[i + c] = (acc[c] + n // 2) // n
        else:
            for y in range(h):
                for x in range(w):
                    acc = [0, 0, 0, 0]
                    n = 0
                    for k in range(-r, r + 1):
                        yy = min(max(y + k, 0), h - 1)
                        j = (yy * w + x) * 4
                        for c in range(4):
                            acc[c] += src[j + c]
                        n += 1
                    i = (y * w + x) * 4
                    for c in range(4):
                        out[i + c] = (acc[c] + n // 2) // n
        return bytes(out)
    tmp = pass1d(data, w, h, radius, True)
    return pass1d(tmp, w, h, radius, False)


def uniform_blur(data: bytes, w: int, h: int, radius: int) -> bytes:
    """失敗の見本：深さに関係なく、全面を同じ半径でぼかす。"""
    _ensure(data, w, h)
    if radius < 1:
        raise DepthUseError("ぼかしの半径が 0 です")
    if radius > MAX_BLUR:
        raise DepthUseError(f"ぼかしの半径は {MAX_BLUR} までです")
    return _box_blur(data, w, h, radius)


def blur_by_depth(data: bytes, w: int, h: int, depth: bytes,
                  min_r: int = 0, max_r: int = 8) -> bytes:
    """深さが 0 に近いほどシャープ、255 に近いほど強くぼかす（レンズそのものではない）。"""
    _ensure(data, w, h)
    if len(depth) != w * h:
        raise DepthUseError("深さの大きさが、画像に合いません")
    min_r, max_r = check_blur(min_r, max_r)
    # 半径ごとの全面ぼかしを用意し、画素ごとに選ぶ
    levels = list(range(min_r, max_r + 1))
    blurred = {0: bytes(data)}
    for r in levels:
        if r > 0:
            blurred[r] = _box_blur(data, w, h, r)
    out = bytearray(w * h * 4)
    span = max_r - min_r
    for i, d in enumerate(depth):
        r = min_r if span == 0 else min_r + int((d / 255.0) * span + 0.5)
        r = min(max(r, min_r), max_r)
        src = blurred[r]
        out[i * 4:(i + 1) * 4] = src[i * 4:(i + 1) * 4]
    return bytes(out)


def describe_light(azimuth: float, elevation: float) -> List[str]:
    return [
        f"光の向き：方位角 {azimuth:.0f}°、仰角 {elevation:.0f}°（高さのモデルは使わない）",
        NOTE_LIGHT,
    ]


def describe_blur(min_r: int, max_r: int) -> List[str]:
    return [
        f"深さに応じたぼかし：近い側 {min_r}、遠い側 {max_r}（レンズそのものではない）",
        NOTE_BLUR,
    ]


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "MAX_BLUR", "NOTE_LIGHT", "NOTE_BLUR", "DepthUseError",
    "check_size", "refuse_real_model", "check_local_file",
    "height_from_gray", "linear_height", "bump_height", "light_vector",
    "shade", "naive_flat_light", "check_blur", "uniform_blur", "blur_by_depth",
    "describe_light", "describe_blur",
]
