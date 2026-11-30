# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-30：明るいふちを線として出す（線画のモデルは使わない。GIMP なしで動く）。

- 明るさの差（Sobel）が大きいところを、新しい画像の線にする
- OpenCV も、線画のモデルも使わない。きれいな線画への変換ではない
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_SIDE = 4000
MIN_THRESH, MAX_THRESH = 1, 200

NOTE = ("結果は目安です。このツールは線画のモデルを動かしていません。"
        "明るさの差が大きいところを、線として出しただけです。"
        "きれいな線画への変換ではありません。最後は、自分の目で確かめてください")


class EdgeLinesError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise EdgeLinesError("幅と高さは 1 画素以上にしてください")
    if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise EdgeLinesError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE} まで）")
    return w, h


def check_thresh(v: int) -> int:
    v = int(v)
    if v < MIN_THRESH or v > MAX_THRESH:
        raise EdgeLinesError(f"しきい値は {MIN_THRESH}〜{MAX_THRESH} にしてください")
    return v


def refuse_real_model(path: Optional[str] = None) -> None:
    """線画のモデルは使わない。"""
    S.refuse_real_model(path)


def refuse_cv() -> None:
    raise EdgeLinesError("このツールは、OpenCV などの外の画像ライブラリを使いません。明るさの差を手元で計算します")


def naive_threshold(data: bytes, w: int, h: int, thresh: int = 128) -> bytes:
    """失敗の見本：ふちではなく、明るさの二値だけを返す。"""
    check_size(w, h)
    out = bytearray(w * h * 4)
    for i in range(w * h):
        y = int(0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2])
        v = 40 if y < thresh else 245
        out[i * 4:i * 4 + 4] = bytes((v, v, v, 255))
    return bytes(out)


def _gray(data: bytes, w: int, h: int) -> List[int]:
    if len(data) != w * h * 4:
        raise EdgeLinesError("画素の数が合いません")
    g = [0] * (w * h)
    for i in range(w * h):
        a = data[i * 4 + 3]
        y = int(0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2])
        g[i] = y if a >= 128 else 255  # 透明は地と同じ明るさ扱い
    return g


def lines(data: bytes, w: int, h: int, thresh: int = 40) -> bytes:
    check_size(w, h)
    thresh = check_thresh(thresh)
    g = _gray(data, w, h)

    def at(x, y):
        return g[y * w + x]

    out = bytearray(w * h * 4)  # 透明
    found = 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            gx = (-at(x - 1, y - 1) + at(x + 1, y - 1)
                  - 2 * at(x - 1, y) + 2 * at(x + 1, y)
                  - at(x - 1, y + 1) + at(x + 1, y + 1))
            gy = (-at(x - 1, y - 1) - 2 * at(x, y - 1) - at(x + 1, y - 1)
                  + at(x - 1, y + 1) + 2 * at(x, y + 1) + at(x + 1, y + 1))
            mag = int(math.hypot(gx, gy))
            if mag >= thresh:
                i = (y * w + x) * 4
                out[i:i + 4] = bytes((40, 40, 40, 255))
                found += 1
    if found == 0:
        raise EdgeLinesError("しきい値以上のふちが見つかりませんでした。しきい値を下げてみてください")
    return bytes(out)


def describe(w: int, h: int, thresh: int, count: Optional[int] = None) -> str:
    extra = f"、線の画素 {count} 個" if count is not None else ""
    return f"明るさの差が {thresh} 以上のところを線にします（{w}×{h}{extra}。線画のモデルは使わない）"
