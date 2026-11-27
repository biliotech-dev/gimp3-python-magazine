# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""塗りつぶしレイヤーの決まり（core.platform）。標準ライブラリだけで動く。

ステップ1-21（塗りつぶしレイヤー）で使う。

- ベタ塗り：GIMP 3.2 のベクターレイヤー（パスの形に塗る）を、画像と同じ大きさの四角で作る。
  色はあとから変えられる
- グラデーション・パターン：ふつうのレイヤーに塗る（画素になる。あとから色は変えられない）
- 名前に入れる文字は layers.clean_label で掃除する
"""
from __future__ import annotations

from typing import List

from .layers import clean_label
from .text import check_color

FILL_PARASITE = "gpm-fill-layer"     # このプラグインが作った塗りつぶしレイヤーにつける印
KINDS = ("solid", "gradient", "pattern")
MAX_PATTERN_NAME = 60
MAX_SIDE = 524288                    # GIMP の画像の1辺の上限


def check_kind(kind) -> str:
    if kind not in KINDS:
        raise ValueError(f"知らない塗りの種類です: {str(kind)[:20]}")
    return kind


def check_pattern_name(name, available) -> str:
    """GIMP に入っているパターンの名前だけを受け付ける（ファイルの場所は受け取らない）。"""
    if not isinstance(name, str) or not name or len(name) > MAX_PATTERN_NAME:
        raise ValueError("パターンの名前を選んでください")
    if name not in available:
        raise ValueError(f"GIMP に入っていないパターンです: {clean_label(name)}")
    return name


def rect_points(width: int, height: int) -> List[float]:
    """画像の四隅を通る、閉じたパスの点（ベジエの制御点3つずつ。角なので3つとも同じ点）。"""
    for v in (width, height):
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_SIDE:
            raise ValueError("画像の大きさが正しくありません")
    pts: List[float] = []
    for x, y in ((0, 0), (width, 0), (width, height), (0, height)):
        pts += [float(x), float(y)] * 3
    return pts


def solid_name(color: str) -> str:
    return "ベタ塗り：" + check_color(color).upper()


def gradient_name(color1: str, color2: str) -> str:
    return f"グラデ：{check_color(color1).upper()}→{check_color(color2).upper()}"


def pattern_name(name: str) -> str:
    return "パターン：" + clean_label(name)
