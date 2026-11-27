# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""Camera Raw 風の補正（core.camraw）。ステップ3-11 Camera Raw フィルター。

- GIMP 3.2 に入っている GEGL のフィルター（色温度・露出・レベル・自然な彩度）を、
  1 つのダイアログの 5 つのスライダーにまとめる
- フィルターは、GIMP の中で小数のまま順につながる。露出で 1 を超えた明るさも、確定するまでは残る
  （白レベルで戻せる。1 つずつ確定すると、255 で切れたところは戻らない）
- フィルターは、レイヤーに「あとから外せる形」（Gimp.DrawableFilter を append_filter）で足す。画素はすぐには変えない
- もう一度かけるときは、前に足した自分のフィルターを外してから足す（重ねがけで 2 倍にしない）
- この部品は GIMP なしで動く。どのフィルターを、どの順番で、どの値で足すかを決めるだけ
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

PREFIX = "GPM Camera Raw"
BASE_K = 6500.0                 # 色温度の基準（ケルビン）
TEMP_RANGE = 1.5                # スライダー ±100 で、基準の 1.5 倍・1/1.5 倍
# 名前・画面の名前・いちばん小さい値・いちばん大きい値・最初の値
SLIDERS: Tuple[Tuple[str, str, float, float, float], ...] = (
    ("temperature", "色温度", -100.0, 100.0, 0.0),
    ("exposure", "露光量", -4.0, 4.0, 0.0),
    ("whites", "白レベル", -100.0, 100.0, 0.0),
    ("shadows", "シャドウ", -100.0, 100.0, 0.0),
    ("vibrance", "自然な彩度", -100.0, 100.0, 0.0),
)
NAMES = tuple(s[0] for s in SLIDERS)


class CamRawError(ValueError):
    pass


def check(values: Dict[str, float]) -> Dict[str, float]:
    """5 つの値を確かめる。足りない値は最初の値。範囲の外・数でない値は断る。"""
    unknown = set(values) - set(NAMES)
    if unknown:
        raise CamRawError(f"知らない設定です：{', '.join(sorted(unknown))}")
    out = {}
    for name, label, lo, hi, default in SLIDERS:
        v = values.get(name, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise CamRawError(f"{label}が数ではありません")
        if not lo <= v <= hi:
            raise CamRawError(f"{label}は {lo:g}〜{hi:g} の間にしてください（いまは {v:g}）")
        out[name] = float(v)
    return out


def temperature_k(t: float) -> float:
    """スライダー（−100〜100、プラスで暖かく）を、GEGL の「なりたい色温度」（ケルビン）にする。

    GEGL の color-temperature は、元の色温度より「なりたい色温度」を高くすると暖かく（赤く）なる
    （GIMP 3.2.8 で、6500→5000 で青く、5000→6500 で赤くなった）。
    """
    return BASE_K * TEMP_RANGE ** (t / 100.0)


def white_point(w: float) -> float:
    """白レベル（−100〜100）を、GEGL の levels の in-high にする。−100 で 2（明るさ 2 倍までを白に収める）、+100 で 0.5。"""
    return 2.0 ** (-w / 100.0)


def gamma(s: float) -> float:
    """シャドウ（−100〜100）を、GIMP の levels の gamma にする。+100 で 2（暗いところほど持ち上がる）、−100 で 0.5。

    GIMP のレベルのフィルターは、最初の設定では明るさを光の量（リニア）のまま扱う。黒（0）と白（1）は動かない。
    """
    return 2.0 ** (s / 100.0)


def title(label: str) -> str:
    return f"{PREFIX}：{label}"


def is_ours(name: str) -> bool:
    return name.startswith(PREFIX + "：")


def plan(values: Dict[str, float]) -> List[Tuple[str, str, Dict[str, float]]]:
    """足すフィルターを、順番どおりに返す（GEGL の名前・フィルターの名前・設定）。0 のものは足さない。

    順番：色温度 → 露出 → 白レベル → シャドウ → 自然な彩度。
    露出のすぐあとに白レベルを置くのは、露出で 1 を超えた明るさを、確定する前に白へ収めるため。
    """
    v = check(values)
    steps: List[Tuple[str, str, Dict[str, float]]] = []
    if v["temperature"]:
        steps.append(("gegl:color-temperature", title("色温度"),
                      {"original-temperature": BASE_K, "intended-temperature": round(temperature_k(v["temperature"]), 1)}))
    if v["exposure"]:
        steps.append(("gegl:exposure", title("露光量"), {"exposure": v["exposure"]}))
    if v["whites"]:
        steps.append(("gegl:levels", title("白レベル"), {"in-high": round(white_point(v["whites"]), 4)}))
    if v["shadows"]:
        steps.append(("gimp:levels", title("シャドウ"), {"gamma": round(gamma(v["shadows"]), 4)}))
    if v["vibrance"]:
        steps.append(("gegl:vibrance", title("自然な彩度"), {"vibrance": v["vibrance"]}))
    return steps


def levels(gray: Sequence[int]) -> int:
    """明るさの段の数（グラデーションが何段に分かれているか）。"""
    return len(set(gray))
