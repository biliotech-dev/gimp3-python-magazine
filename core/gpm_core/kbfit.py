# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-25：目標の容量（KB）に収める書き出しの、品質の探し方（GIMP なしで動く部分）。

- 品質は、いちばん高いものから二分探索で探す（1 つずつ下げると、書き出しの回数が多く、5 刻みだと取りこぼす）
- 「KB」は、最初は 1KB＝1000 バイト（きびしいほう）。1024 バイトも選べる。どちらで比べたかを必ず出す
- 下限の品質より下げない。収まらなければ書かずに、縮める幅の目安を出す
- 書き出しを数える回数に上限をつける
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

FORMATS = ("jpeg", "webp")
UNITS = {"1000": 1000, "1024": 1024}
MIN_KB, MAX_KB = 5, 50000
Q_LOW, Q_HIGH = 10, 95          # 選べる下限の品質の範囲と、探す上限（95 より上は、容量のわりにきれいにならない目安）
MAX_TRIES = 12


class FitError(ValueError):
    pass


def target_bytes(kb: int, unit: str = "1000") -> int:
    if isinstance(kb, bool) or not isinstance(kb, int) or not MIN_KB <= kb <= MAX_KB:
        raise FitError(f"目標の容量は {MIN_KB}〜{MAX_KB}KB の整数にしてください")
    if unit not in UNITS:
        raise FitError("KB の数え方は 1000 か 1024 です")
    return kb * UNITS[unit]


def check_min_quality(q: int) -> int:
    if isinstance(q, bool) or not isinstance(q, int) or not Q_LOW <= q <= Q_HIGH:
        raise FitError(f"下限の品質は {Q_LOW}〜{Q_HIGH} です")
    return q


def kb_text(n: int) -> str:
    """同じバイト数を、2 つの数え方で。"""
    return f"{n:,} バイト（{n / 1000:.1f}KB／{n / 1024:.1f}KiB）"


def search(size_of: Callable[[int], int], limit: int, q_min: int, q_max: int = Q_HIGH
           ) -> Tuple[Optional[int], List[Tuple[int, int]]]:
    """limit バイト以下になる、いちばん高い品質を二分探索で探す。

    品質を上げると容量がふえる（ほぼ単調）とみなす。見つけた品質と、試した (品質, バイト) の並びを返す。
    """
    tried: Dict[int, int] = {}

    def size(q):
        if q not in tried:
            if len(tried) >= MAX_TRIES:
                raise FitError("書き出しの回数が上限を超えました")
            tried[q] = int(size_of(q))
        return tried[q]

    lo, hi, best = q_min, q_max, None
    while lo <= hi:
        mid = (lo + hi + 1) // 2
        if size(mid) <= limit:
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    return best, list(tried.items())


def search_naive(size_of: Callable[[int], int], limit: int, start: int = 100, step: int = 5, stop: int = 1
                 ) -> Tuple[Optional[int], List[Tuple[int, int]]]:
    """失敗の見本：100 から 5 ずつ下げて、最初に収まった品質（使わない）。下限もない。"""
    tried = []
    q = start
    while q >= stop:
        s = int(size_of(q))
        tried.append((q, s))
        if s <= limit:
            return q, tried
        q -= step
    return None, tried


def suggest_width(width: int, size_at_min: int, limit: int) -> int:
    """下限の品質でも大きいとき、縮める幅の目安。容量は画素の数にだいたい比例するとみて、1 割の余裕をみる。"""
    if size_at_min <= 0:
        return width
    f = math.sqrt(limit / size_at_min) * 0.9
    return max(16, min(width, int(width * f)))


def output_name(stem: str, fmt: str, kb: int) -> str:
    return f"{stem}-{kb}KB" + (".jpg" if fmt == "jpeg" else ".webp")


def describe(fmt: str, q: int, size: int, limit: int, unit: str, tries: int) -> str:
    return (f"{fmt.upper()} 品質 {q} で {kb_text(size)}。目標 {limit // UNITS[unit]}KB"
            f"（1KB＝{unit} バイトで {limit:,} バイト）以下。書き出して試したのは {tries} 回")


NOTE_UNIT = ("出す先の「KB」が 1000 バイトか 1024 バイトか分からないときは、1KB＝1000 バイト（きびしいほう）で合わせてください")
NOTE_LOOK = "容量は収まっても、きれいかどうかは別です。書き出した画像を、等倍で目でも見てください"
