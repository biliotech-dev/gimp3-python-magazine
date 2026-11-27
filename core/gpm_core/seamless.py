# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""シームレス（つなぎ目なく並べられる）かどうかの目安を数える（core.platform）。標準ライブラリだけで動く。

ステップ2-8（シームレスの確認）で使う。

- 画像の右端の列と左端の列、下端の行と上端の行を比べる（並べたときに、となり合うところ）
- 1 画素の差は diff.pixel_diff と同じ（R・G・B・A の差のうち、いちばん大きいもの。0〜255）
- 中のとなり合う列どうし（行どうし）の差を、全部数えて平均し、「ふだんの差」として継ぎ目の差と比べる
- しま模様のようなくっきりした模様では、つながっていても「目立つおそれ」と出ることがある。
  模様の幅のずれ（形のずれ）は、この数字では区別できない。3x3 の画像を見て決める
- 判定は目安。「目立ちにくい」でも、見てわかる継ぎ目が残ることはある（T17）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Sequence, Tuple

from .diff import pixel_diff

MIN_SIDE, MAX_SIDE = 8, 2000        # 3x3 にすると最大 6000x6000
THRESHOLD = (1, 255, 24)            # 印をつける差：最小・最大・最初の値
SAMPLES = MAX_SIDE                  # となり合う 2 本を、最大この数だけ数える（2000px までなら全部）


def check_tile_size(width: int, height: int) -> None:
    if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE):
        raise ValueError(f"確かめられる大きさは、縦横とも {MIN_SIDE}〜{MAX_SIDE}px です（いまは {width}x{height}）。"
                         "大きいときは、縮めた複製で確かめてください")


def check_threshold(t) -> int:
    if isinstance(t, bool) or not isinstance(t, int) or not THRESHOLD[0] <= t <= THRESHOLD[1]:
        raise ValueError(f"印をつける差は {THRESHOLD[0]}〜{THRESHOLD[1]} の整数です")
    return t


@dataclass
class Seam:
    mean: float          # 継ぎ目の差の平均
    peak: int            # いちばん大きい差
    over: int            # しきい値より大きい画素の数
    length: int          # 継ぎ目の長さ（px）
    marks: bytes         # 1 画素ごとに、しきい値より大きければ 1


def seam(a: bytes, b: bytes, threshold: int) -> Seam:
    """となり合う 2 本（a の右端／下端と、b の左端／上端）の差。"""
    check_threshold(threshold)
    d = pixel_diff(a, b)
    marks = bytes(1 if v > threshold else 0 for v in d)
    return Seam(sum(d) / len(d), max(d), sum(marks), len(d), marks)


def sample_positions(n: int, samples: int = SAMPLES) -> List[int]:
    """0〜n-2 のうち、となり合う 2 本の左（上）の位置を、最大 samples か所、均等に選ぶ。"""
    if n < 2:
        return []
    k = min(samples, n - 1)
    return sorted({round(i * (n - 2) / max(1, k - 1)) for i in range(k)})


def inner_mean(get_line: Callable[[int], bytes], n: int) -> float:
    """中のとなり合う 2 本の差の平均（ふだんの差）。get_line(i) は i 本目の画素。"""
    vals = []
    for i in sample_positions(n):
        d = pixel_diff(get_line(i), get_line(i + 1))
        vals.append(sum(d) / len(d))
    return sum(vals) / len(vals) if vals else 0.0


def verdict(seam_mean: float, inner: float) -> str:
    """目安の判定。ふだんの差の 1.5 倍 + 2 までなら「目立ちにくい」。"""
    return "目立ちにくい" if seam_mean <= inner * 1.5 + 2 else "継ぎ目が目立つおそれ"


def runs(marks: bytes) -> List[Tuple[int, int]]:
    """印（1）が続くところの (始まり, 長さ) の一覧。"""
    out, start = [], None
    for i, m in enumerate(marks):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append((start, i - start))
            start = None
    if start is not None:
        out.append((start, len(marks) - start))
    return out


def describe(name: str, s: Seam, inner: float) -> str:
    return (f"{name}：平均 {s.mean:.1f}・最大 {s.peak}（ふだんの差 {inner:.1f}）→ {verdict(s.mean, inner)}")
