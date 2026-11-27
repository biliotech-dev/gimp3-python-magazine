# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""2 枚の画像の違いを数える（core.check）。標準ライブラリだけで動く。

ステップ2-2（差分の強調・左右比較）で使う。

- 同じ大きさの 2 枚の画素（R'G'B'A 1 色 1 バイト）を比べ、違う画素の印（255／0）を作る
- 1 つの画素の差は、R・G・B・A の差のうち、いちばん大きいもの（0〜255）
- 差が「しきい値」以下なら、同じとみなす（JPEG のざらつきなどを拾わないため）
- 両方とも完全に透明な画素は、中に残った色が違っても、同じとみなす（見えないので）
- 違うところを囲む四角と、割合の文字を作る
"""
from __future__ import annotations

import operator
from typing import Optional, Tuple

MAX_PIXELS = 16_000_000                  # 1 回に比べる画素の上限
THRESHOLD = (0, 255, 16)                 # しきい値：最小・最大・最初の値
GROW = (0, 50, 4)                        # 印を太らせる幅（px）


def check_pixels(width: int, height: int) -> None:
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise ValueError(f"比べる画像が大きすぎます（{MAX_PIXELS:,} 画素まで）")


def check_same_size(a: Tuple[int, int], b: Tuple[int, int]) -> None:
    if tuple(a) != tuple(b):
        raise ValueError(f"大きさが違います（前 {a[0]}x{a[1]}・後 {b[0]}x{b[1]}）。"
                         "先に同じ大きさにそろえてください")


def check_threshold(t: int) -> int:
    if not isinstance(t, int) or isinstance(t, bool) or not THRESHOLD[0] <= t <= THRESHOLD[1]:
        raise ValueError(f"しきい値は {THRESHOLD[0]}〜{THRESHOLD[1]} の整数です")
    return t


def threshold_table(t: int) -> bytes:
    """差（0〜255）→ しきい値より大きければ 255、そうでなければ 0 の表。"""
    check_threshold(t)
    return bytes(255 if d > t else 0 for d in range(256))


_VISIBLE = bytes([0] + [255] * 255)       # 不透明度 0 → 0、それ以外 → 255


def pixel_diff(a: bytes, b: bytes) -> bytes:
    """1 画素ごとの差（0〜255）。R・G・B・A の差のうち、いちばん大きいもの。

    両方とも完全に透明なら 0 にする。
    """
    if len(a) != len(b) or len(a) % 4:
        raise ValueError("比べる 2 つの画素の数が違います")
    if not a:
        raise ValueError("比べる画素がありません")
    chans = [map(abs, map(operator.sub, a[i::4], b[i::4])) for i in range(4)]
    d = bytes(map(max, *chans))
    seen = bytes(map(operator.or_, a[3::4], b[3::4])).translate(_VISIBLE)
    return bytes(map(operator.and_, d, seen))


def diff_mask(a: bytes, b: bytes, threshold: int) -> Tuple[bytes, int, int]:
    """違う画素の印（255／0）、その数、いちばん大きい差 を返す。"""
    d = pixel_diff(a, b)
    mask = d.translate(threshold_table(threshold))
    return mask, mask.count(255), max(d)


def bounding_box(mask: bytes, width: int) -> Optional[Tuple[int, int, int, int]]:
    """印（255）のある画素を囲む四角 (x, y, w, h)。印がなければ None。"""
    if width <= 0 or len(mask) % width:
        raise ValueError("印の並びと幅が合いません")
    height = len(mask) // width
    x1 = y1 = None
    x2 = y2 = -1
    for y in range(height):
        row = mask[y * width:(y + 1) * width]
        first = row.find(255)
        if first < 0:
            continue
        last = row.rfind(255)
        if y1 is None:
            y1 = y
        y2 = y
        x1 = first if x1 is None else min(x1, first)
        x2 = max(x2, last)
    if y1 is None:
        return None
    return x1, y1, x2 - x1 + 1, y2 - y1 + 1


def ratio_text(count: int, total: int) -> str:
    if total <= 0:
        return "0%"
    r = count * 100 / total
    if 0 < r < 0.01:
        return "0.01% 未満"
    return f"{r:.2f}%"
