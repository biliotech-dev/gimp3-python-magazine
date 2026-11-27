# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-32：数を数える（つながった部分を数える。GIMP なしで動く部分）。

決まり
- 白黒にした画像（1 画素 1 バイト）で、つながった部分を数える。外部のライブラリは使わない
- つながりは、ななめも数える 8 方向が既定（4 方向だと、ななめの細い線が 1 画素ずつ別に数えられたため）
- 小さすぎる部分（ごみ・ノイズ）は数えない。何個はずしたかは出す
- ほかよりずっと大きい部分は「くっついているかも」と知らせる（分けはしない）
- 数える画素は 400 万画素まで。大きい画像は、呼ぶ側で縮めてから渡す
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import List, Sequence, Tuple

MAX_PIXELS = 4_000_000
MAX_LABELS = 500


class CountError(ValueError):
    pass


@dataclass
class Blob:
    area: int
    x0: int
    y0: int
    x1: int
    y1: int
    cx: float
    cy: float


def analysis_scale(w: int, h: int, max_pixels: int = MAX_PIXELS) -> int:
    """数えるときに縮める倍率（1 なら縮めない）。"""
    s = 1
    while (w // s) * (h // s) > max_pixels:
        s += 1
    return s


def otsu(gray: bytes) -> int:
    """大津の方法で、白と黒に分けるしきい値（0〜255）。"""
    hist = [0] * 256
    for v in gray:
        hist[v] += 1
    total = len(gray)
    if total == 0:
        raise CountError("画素がありません")
    sum_all = sum(i * c for i, c in enumerate(hist))
    best, best_t, w0, sum0 = -1.0, 128, 0, 0
    for t in range(256):
        w0 += hist[t]
        if w0 == 0:
            continue
        w1 = total - w0
        if w1 == 0:
            break
        sum0 += t * hist[t]
        m0, m1 = sum0 / w0, (sum_all - sum0) / w1
        between = w0 * w1 * (m0 - m1) ** 2
        if between > best:
            best, best_t = between, t
    return best_t + 1          # この値より暗い（小さい）画素を「暗い側」にする


def make_mask(gray: bytes, threshold: int, dark: bool = True) -> bytearray:
    """dark=True なら threshold より暗い画素を 1、False なら threshold 以上を 1。"""
    if not 1 <= threshold <= 255:
        raise CountError("しきい値は 1〜255 です")
    if dark:
        return bytearray(1 if v < threshold else 0 for v in gray)
    return bytearray(1 if v >= threshold else 0 for v in gray)


def components(mask: Sequence[int], w: int, h: int, connectivity: int = 8) -> List[Blob]:
    """つながった部分（1 の画素のかたまり）。上から下、左から右の順。"""
    if connectivity not in (4, 8):
        raise CountError("つながりは 4 か 8 です")
    if w * h > MAX_PIXELS:
        raise CountError(f"数える画素が多すぎます（{w}×{h}。{MAX_PIXELS // 10000} 万画素まで）")
    if len(mask) != w * h:
        raise CountError("画素の数が、幅×高さとちがいます")
    parent = [0]                           # 0 は「なし」

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    labels = [0] * (w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            i = row + x
            if not mask[i]:
                continue
            near = []
            if x > 0 and labels[i - 1]:
                near.append(labels[i - 1])
            if y > 0:
                up = i - w
                if labels[up]:
                    near.append(labels[up])
                if connectivity == 8:
                    if x > 0 and labels[up - 1]:
                        near.append(labels[up - 1])
                    if x < w - 1 and labels[up + 1]:
                        near.append(labels[up + 1])
            if not near:
                parent.append(len(parent))
                labels[i] = len(parent) - 1
                continue
            roots = {find(n) for n in near}
            r = min(roots)
            for o in roots:
                parent[o] = r
            labels[i] = r
    stats = {}
    for i, lab in enumerate(labels):
        if not lab:
            continue
        r = find(lab)
        x, y = i % w, i // w
        s = stats.get(r)
        if s is None:
            stats[r] = [1, x, y, x, y, x, y]
        else:
            s[0] += 1
            s[1] = min(s[1], x)
            s[2] = min(s[2], y)
            s[3] = max(s[3], x)
            s[4] = max(s[4], y)
            s[5] += x
            s[6] += y
    blobs = [Blob(a, x0, y0, x1, y1, sx / a, sy / a) for a, x0, y0, x1, y1, sx, sy in stats.values()]
    return sorted(blobs, key=lambda b: (b.y0, b.x0))


def drop_small(blobs: Sequence[Blob], min_area: int) -> Tuple[List[Blob], int]:
    kept = [b for b in blobs if b.area >= min_area]
    return kept, len(blobs) - len(kept)


def suspects(blobs: Sequence[Blob], factor: float = 1.8) -> List[int]:
    """ほかよりずっと大きい部分の番号（1 から）。3 個以上あるときだけ見る。"""
    if len(blobs) < 3:
        return []
    m = median(b.area for b in blobs)
    return [i for i, b in enumerate(blobs, 1) if b.area >= factor * m]


def number_order(blobs: Sequence[Blob], band: int = 20) -> List[Blob]:
    """番号の順：上の段から、同じ段（band 画素ごと）は左から。"""
    return sorted(blobs, key=lambda b: (int(b.cy // band), b.cx))
