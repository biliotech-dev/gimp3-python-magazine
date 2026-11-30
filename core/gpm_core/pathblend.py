# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-29：同じ点数のパスの中間を並べる（変形のモデルは使わない。GIMP なしで動く）。

- 点の数が同じ 2 つのパスのあいだを、直線で補間して中間の形を並べる
- 点の数が違うときは断る。変形のモデルは使わない
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import pathbool as P
from . import selectai as S

MAX_POINTS = P.MAX_POINTS
MAX_STEPS = 8
MIN_STEPS = 1
Point = Tuple[float, float]
Poly = List[Point]

NOTE = ("結果は目安です。このツールは変形のモデルを動かしていません。"
        "点の数が同じ 2 つのパスのあいだを、直線で補間しただけです。"
        "最後は、自分の目で確かめてください")


class PathBlendError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """形を変形するモデルは使わない。"""
    S.refuse_real_model(path)


def check_poly(pts: Sequence[Point], label: str) -> Poly:
    try:
        return P.check_poly(pts, label)
    except P.PathBoolError as e:
        raise PathBlendError(str(e)) from None


def check_pair(a: Sequence[Point], b: Sequence[Point]) -> Tuple[Poly, Poly]:
    a = check_poly(a, "1 つ目のパス")
    b = check_poly(b, "2 つ目のパス")
    if len(a) != len(b):
        raise PathBlendError(f"点の数が違います（{len(a)} と {len(b)}）。同じ数のパスを選んでください")
    return a, b


def check_steps(n: int) -> int:
    n = int(n)
    if n < MIN_STEPS or n > MAX_STEPS:
        raise PathBlendError(f"中間の数は {MIN_STEPS}〜{MAX_STEPS} にしてください")
    return n


def lerp(a: Sequence[Point], b: Sequence[Point], t: float) -> Poly:
    a, b = check_pair(a, b)
    out: Poly = []
    for (x0, y0), (x1, y1) in zip(a, b):
        out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def intermediates(a: Sequence[Point], b: Sequence[Point], n: int) -> List[Poly]:
    a, b = check_pair(a, b)
    n = check_steps(n)
    return [lerp(a, b, i / (n + 1)) for i in range(1, n + 1)]


def naive_overlay(a: Sequence[Point], b: Sequence[Point]) -> List[Poly]:
    """失敗の見本：補間せず、2 つの形をそのまま返す。"""
    return [list(a), list(b)]


def describe(n: int, points: int) -> str:
    return f"中間の形を {n} 個並べます（各 {points} 点。変形のモデルは使わない）"
