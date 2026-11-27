# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""調整レイヤーとクリップの決まり（core.platform）。標準ライブラリだけで動く。

ステップ1-19（調整レイヤー）と1-20（クリッピングマスク）で使う。

- 調整の種類ごとに、GEGL の操作の名前と、強さ（-100〜100）から決める値を、表で持つ
  （文字で受け取った操作の名前を、そのまま GIMP に渡さない。表にあるものだけを使う）
- レイヤーにつける名前を作る（名前に入れる文字は layers.clean_label で掃除する）
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from .layers import clean_label

MIN_STRENGTH, MAX_STRENGTH = -100, 100
CLIP_PARASITE = "gpm-clip-group"     # このプラグインが作ったクリップのグループにつける印

# 種類 → (GEGL の操作, 表示名, 強さを使うか)
PRESETS: Dict[str, Tuple[str, str, bool]] = {
    "brightness": ("gegl:brightness-contrast", "明るさ", True),
    "contrast": ("gegl:brightness-contrast", "コントラスト", True),
    "saturation": ("gegl:saturation", "彩度", True),
    "warmth": ("gegl:color-temperature", "温かみ", True),
    "exposure": ("gegl:exposure", "露出", True),
    "invert": ("gegl:invert-gamma", "色の反転", False),
}


def check_strength(strength) -> int:
    if isinstance(strength, bool) or not isinstance(strength, int):
        raise ValueError("強さは整数で指定してください")
    if not MIN_STRENGTH <= strength <= MAX_STRENGTH:
        raise ValueError(f"強さは {MIN_STRENGTH}〜{MAX_STRENGTH} です")
    return strength


def preset_params(kind: str, strength: int) -> Tuple[str, List[Tuple[str, float]]]:
    """(GEGL の操作の名前, [(設定の名前, 値)]) を返す。

    - 明るさ：brightness ＝ 強さ ÷ 200（-0.5〜0.5）
    - コントラスト：contrast ＝ 1 ＋ 強さ ÷ 100（0〜2。1 がそのまま）
    - 彩度：scale ＝ 1 ＋ 強さ ÷ 100（0 で白黒、2 で2倍）。
      白黒には公式の「脱色」（gimp:desaturate）も使え、パススルーのグループでも非破壊で効く。
      ここでは、フィルターの種類を少なく保つために、彩度 -100 で色を抜く
    - 温かみ：intended-temperature ＝ 6500 ＋ 強さ × 20（4500〜8500K）。
      GEGL は画素に「元の光の色 ÷ 目標の光の色」を掛ける。目標を上げる（光はもっと青かった、と見積もる）と、
      赤みを足して補正する。GIMP 3.2.8 の実測でも、元を 6500K のまま目標を上げると赤みが増え、下げると青みが増えた
    - 露出：exposure ＝ 強さ ÷ 50（-2〜2 EV）
    - 色の反転：強さは使わない
    """
    if kind not in PRESETS:
        raise ValueError(f"知らない調整の種類です: {str(kind)[:20]}")
    s = check_strength(strength)
    op = PRESETS[kind][0]
    if kind == "brightness":
        return op, [("brightness", s / 200)]
    if kind == "contrast":
        return op, [("contrast", 1 + s / 100)]
    if kind == "saturation":
        return op, [("scale", 1 + s / 100)]
    if kind == "warmth":
        return op, [("intended-temperature", 6500.0 + s * 20)]
    if kind == "exposure":
        return op, [("exposure", s / 50)]
    return op, []


def adjust_name(kind: str, strength: int) -> str:
    """「調整：明るさ +20」のような名前。"""
    if kind not in PRESETS:
        raise ValueError("知らない調整の種類です")
    label, uses = PRESETS[kind][1], PRESETS[kind][2]
    return f"調整：{label} {check_strength(strength):+d}" if uses else f"調整：{label}"


def scope_group_name(target_name: str) -> str:
    return "調整の範囲：" + clean_label(target_name, 30)


def clip_group_name(base_name: str) -> str:
    return "クリップ：" + clean_label(base_name, 30)
