# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ひな形（チラシ・SNS）の大きさとガイドの位置（core.layout）。標準ライブラリだけで動く。

ステップ1-24 で使う。

- チラシは、paper.PAPERS の紙（A4・B5・A3・B4。B 列は日本の JIS）に、まわりの塗り足しと、内側の余白をつける。
  塗り足し・余白は目安で、決まりではない。印刷所の指定に合わせる
- SNS は、sns.BUILTIN_PRESETS（公式の説明にある数字だけ）の大きさと、安全な範囲を使う
- ガイドの位置は、仕上がりの四辺・安全な範囲の四辺・真ん中
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import paper, sns
from .paper import Rect
from .safety import check_image_size

TEMPLATE_PARASITE = "gpm-template"
GROUPS = ("文字", "写真")            # 上から。いちばん下に「背景」のレイヤーを置く
FLYERS: Dict[str, str] = {"flyer-a4": "a4", "flyer-b5": "b5", "flyer-a3": "a3", "flyer-b4": "b4"}
SNS: Dict[str, str] = {"sns-" + k: k for k in sns.BUILTIN_PRESETS}


@dataclass(frozen=True)
class Plan:
    preset: str
    label: str
    width: int
    height: int
    trim: Rect           # 仕上がり（SNS は画像全体）
    safe: Rect           # 文字や顔を入れておく範囲
    dpi: Optional[int]   # チラシだけ
    source: str          # 数字の出どころ（記録だけ。開かない）


def preset_ids() -> List[str]:
    return list(FLYERS) + list(SNS)


def flyer_plan(preset: str, landscape: bool, dpi: int, bleed_mm: float, safe_mm: float) -> Plan:
    if preset not in FLYERS:
        raise ValueError(f"知らないチラシの大きさです: {str(preset)[:20]}")
    paper.check_dpi(dpi)
    paper.check_mm("塗り足し", bleed_mm, 0, 5)
    paper.check_mm("内側の余白", safe_mm, 0, 30)
    key = FLYERS[preset]
    w_mm, h_mm = paper.paper_mm(key, landscape)
    b = paper.px(bleed_mm, dpi)
    tw, th = paper.px(w_mm, dpi), paper.px(h_mm, dpi)
    W, H = tw + 2 * b, th + 2 * b
    check_image_size(W, H)
    s = paper.px(safe_mm, dpi)
    if 2 * s >= min(tw, th):
        raise ValueError("内側の余白が大きすぎます")
    label = f"チラシ {paper.PAPERS[key][0]}（{w_mm:g}×{h_mm:g}mm）"
    return Plan(preset, label, W, H, Rect(b, b, tw, th), Rect(b + s, b + s, tw - 2 * s, th - 2 * s), dpi,
                "paper.PAPERS（A 列は ISO 216、B 列は JIS）")


def sns_plan(preset: str) -> Plan:
    if preset not in SNS:
        raise ValueError(f"知らない SNS の大きさです: {str(preset)[:30]}")
    p = sns.BUILTIN_PRESETS[SNS[preset]]
    W, H = p.canvas
    top, bottom, left, right = p.margins
    x, y = int(left + 0.5), int(top + 0.5)                     # 四捨五入（0.5 は上へ）
    w, h = int(W - left - right + 0.5), int(H - top - bottom + 0.5)
    return Plan(preset, p.label, W, H, Rect(0, 0, W, H), Rect(x, y, w, h), None, p.source)


def plan_for(preset: str, landscape: bool, dpi: int, bleed_mm: float, safe_mm: float) -> Plan:
    if preset in FLYERS:
        return flyer_plan(preset, landscape, dpi, bleed_mm, safe_mm)
    return sns_plan(preset)


def guide_positions(plan: Plan) -> Tuple[List[int], List[int]]:
    """(縦のガイドの x, 横のガイドの y)。画像の端（0 と幅・高さ）は入れない。"""
    xs, ys = set(), set()
    for r in (plan.trim, plan.safe):
        xs.update((r.x, r.x + r.w))
        ys.update((r.y, r.y + r.h))
    xs.add(plan.trim.x + plan.trim.w // 2)
    ys.add(plan.trim.y + plan.trim.h // 2)
    return (sorted(x for x in xs if 0 < x < plan.width), sorted(y for y in ys if 0 < y < plan.height))
