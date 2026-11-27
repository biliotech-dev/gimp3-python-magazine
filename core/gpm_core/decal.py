# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-33：面に貼る（布のしわの陰影とゆがみを、上に置いた絵に乗せる。GIMP なしで動く部分）。

決まり
- 下の写真の明るさを、置いた絵の場所の「真ん中の明るさ（中央値）」で割って、陰影の倍率にする
  （明るさをそのまま掛けると、暗い色の布の上で絵ぜんたいが暗くなった。乗算で重ねると、白いところが布の色になった）
- しわのゆがみは、ぼかした明るさの坂（となりとの差）の向きに、最大 MAX_SHIFT 画素まで絵をずらす
- AI ではない。外のライブラリは使わない。1 回に扱うのは 200 万画素まで
"""
from __future__ import annotations

from statistics import median
from typing import List, Tuple

MAX_PIXELS = 2_000_000
MAX_SHIFT = 20
MAX_BLUR = 20


class DecalError(ValueError):
    pass


def check_region(w: int, h: int) -> None:
    if w <= 0 or h <= 0:
        raise DecalError("絵がキャンバスの中にありません")
    if w * h > MAX_PIXELS:
        raise DecalError(f"絵が大きすぎます（{w}×{h}。{MAX_PIXELS // 10000} 万画素まで）。絵を縮めてから使ってください")


def luma(rgb: bytes) -> List[int]:
    """R'G'B' 8 ビットの並び → 明るさ（0〜255）。"""
    return [(299 * rgb[i] + 587 * rgb[i + 1] + 114 * rgb[i + 2] + 500) // 1000 for i in range(0, len(rgb), 3)]


def box_blur(gray, w: int, h: int, r: int) -> List[float]:
    """たて・よこの箱ぼかし（半径 r）。はしは、はしの値をのばす。"""
    if not 0 <= r <= MAX_BLUR:
        raise DecalError(f"ぼかしは 0〜{MAX_BLUR} です")
    g = [float(v) for v in gray]
    if r == 0:
        return g
    n = 2 * r + 1
    tmp = [0.0] * (w * h)
    for y in range(h):
        row = y * w
        s = sum(g[row + min(max(k, 0), w - 1)] for k in range(-r, r + 1))
        for x in range(w):
            tmp[row + x] = s / n
            s += g[row + min(x + r + 1, w - 1)] - g[row + max(x - r, 0)]
    out = [0.0] * (w * h)
    for x in range(w):
        s = sum(tmp[min(max(k, 0), h - 1) * w + x] for k in range(-r, r + 1))
        for y in range(h):
            out[y * w + x] = s / n
            s += tmp[min(y + r + 1, h - 1) * w + x] - tmp[max(y - r, 0) * w + x]
    return out


def shading(gray, strength: float) -> List[float]:
    """陰影の倍率。中央値の明るさで 1.0。strength は 0〜1（0 なら陰影なし）。0.2〜1.6 におさめる。"""
    if not 0.0 <= strength <= 1.0:
        raise DecalError("陰影の強さは 0〜100% です")
    m = max(1.0, median(gray))
    return [min(1.6, max(0.2, 1.0 + (v / m - 1.0) * strength)) for v in gray]


FULL_SLOPE = 3.5   # 1 画素で明るさが 3.5 変わる坂（ぼかしたあと）で、ゆがみを最大にする


def shifts(gray, w: int, h: int, amount: float) -> Tuple[List[float], List[float]]:
    """しわのゆがみ（画素）。坂の急さ FULL_SLOPE 以上のところで amount 画素、ゆるい坂は小さいまま。
    （いちばん急な坂を必ず amount 画素にすると、しわのない布のざらつきまで最大にふくらむ）"""
    if not 0 <= amount <= MAX_SHIFT:
        raise DecalError(f"しわのゆがみは 0〜{MAX_SHIFT} 画素です")
    gx = [0.0] * (w * h)
    gy = [0.0] * (w * h)
    for y in range(h):
        for x in range(w):
            i = y * w + x
            gx[i] = (gray[y * w + min(x + 1, w - 1)] - gray[y * w + max(x - 1, 0)]) / 2
            gy[i] = (gray[min(y + 1, h - 1) * w + x] - gray[max(y - 1, 0) * w + x]) / 2
    top = max(max(map(abs, gx)), max(map(abs, gy)))
    if top == 0 or amount == 0:
        return [0.0] * (w * h), [0.0] * (w * h)
    k = amount / max(top, FULL_SLOPE)
    return [v * k for v in gx], [v * k for v in gy]


def apply(art: bytes, w: int, h: int, factors, dx, dy) -> bytearray:
    """絵（R'G'B'A 8 ビット）を、ずらして陰影を掛けた新しい並びにする。元の並びは変えない。"""
    check_region(w, h)
    if len(art) != w * h * 4 or not len(factors) == len(dx) == len(dy) == w * h:
        raise DecalError("画素の数が、幅×高さとちがいます")
    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            i = y * w + x
            sx = min(max(int(round(x - dx[i])), 0), w - 1)
            sy = min(max(int(round(y - dy[i])), 0), h - 1)
            j = (sy * w + sx) * 4
            f = factors[i]
            o = i * 4
            out[o] = min(255, int(art[j] * f + 0.5))
            out[o + 1] = min(255, int(art[j + 1] * f + 0.5))
            out[o + 2] = min(255, int(art[j + 2] * f + 0.5))
            out[o + 3] = art[j + 3]
    return out
