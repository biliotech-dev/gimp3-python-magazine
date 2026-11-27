# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""段階フィルター・円形フィルターの決まり（core.platform）。標準ライブラリだけで動く。

ステップ2-6（段階・円形フィルター）で使う。

- 段階（linear）：画像の端（上・下・左・右）でいちばん強く効き、決めた長さで 0 になる
- 円形（radial）：中心からの距離で効き方を変える。最初は「外側ほど強く」（周辺を暗くする、など）
- 位置と長さは、画像の大きさに対する % で受け取り、範囲を確かめてから座標にする
- 調整の種類と強さは adjust.PRESETS の表にあるものだけ（ステップ1-19 と同じ）
"""
from __future__ import annotations

import math
from typing import Tuple

from .adjust import PRESETS, check_strength

SHAPES = ("linear", "radial")
EDGES = ("top", "bottom", "left", "right")
EDGE_NAMES = {"top": "上", "bottom": "下", "left": "左", "right": "右"}
KINDS = tuple(k for k, v in PRESETS.items() if v[2])


def _pct(where: str, v, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{where} は整数で指定してください")
    if not lo <= v <= hi:
        raise ValueError(f"{where} は {lo}〜{hi}% です（いまは {v}）")
    return v


def check_kind(kind: str, strength: int) -> None:
    if kind not in KINDS:
        raise ValueError(f"調整の種類は {', '.join(KINDS)} のどれかです")
    check_strength(strength)
    if strength == 0:
        raise ValueError("強さが 0 だと、何も変わりません")


def linear_points(width: int, height: int, edge: str, length: int) -> Tuple[float, float, float, float]:
    """段階の線の (始め x, y, 終わり x, y)。始め（端）でいちばん強く、終わりで 0。"""
    if edge not in EDGES:
        raise ValueError("端は top・bottom・left・right のどれかです")
    _pct("長さ", length, 5, 100)
    if edge == "top":
        return 0.0, 0.0, 0.0, height * length / 100
    if edge == "bottom":
        return 0.0, float(height), 0.0, height * (1 - length / 100)
    if edge == "left":
        return 0.0, 0.0, width * length / 100, 0.0
    return float(width), 0.0, width * (1 - length / 100), 0.0


def radial_points(width: int, height: int, cx: int, cy: int, radius: int) -> Tuple[float, float, float, float]:
    """円の (中心 x, y, 半径の端 x, y)。半径は、画像の対角線の半分に対する %。"""
    _pct("中心の横の位置", cx, 0, 100)
    _pct("中心の縦の位置", cy, 0, 100)
    _pct("半径", radius, 5, 200)
    x, y = width * cx / 100, height * cy / 100
    r = math.hypot(width, height) / 2 * radius / 100
    return x, y, x + r, y


def layer_name(shape: str, kind: str, strength: int, edge: str = "top", length: int = 50,
               radius: int = 100, inside: bool = False) -> str:
    """「段階フィルター：明るさ -40（上から 50%）」のような名前。"""
    if shape not in SHAPES:
        raise ValueError("形は linear か radial です")
    label = f"{PRESETS[kind][1]} {strength:+d}"
    if shape == "linear":
        return f"段階フィルター：{label}（{EDGE_NAMES[edge]}から {length}%）"
    return f"円形フィルター：{label}（{'内側' if inside else '外側'}・半径 {radius}%）"
