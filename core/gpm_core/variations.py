# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""設定違いのバリエーション（core.platform）。標準ライブラリだけで動く。

ステップ2-4（バリエーション一覧）で使う。

- 「-40, -20, 0, 20, 40」のような強さの並びを読む。整数・-100〜100・9 個まで
- 「元のまま」（強さ 0）が入っていなければ足す。比べる基準がないと、どれが良いか決められないため
- 小さい順に並べ、同じ値は1つにする
- 一覧のマスにつける見出しを作る
"""
from __future__ import annotations

import re
from typing import List

from .adjust import PRESETS, check_strength
from .safety import MAX_PIXELS

MAX_VARIANTS = 9
MAX_COPY_PIXELS = MAX_PIXELS * 2        # 仮想コピー（レイヤー）全部の画素の合計の上限
KINDS = tuple(k for k, v in PRESETS.items() if v[2])      # 強さを使う種類だけ（色の反転は除く）
_SPLIT = re.compile(r"[,\s、，]+")
_NUM = re.compile(r"[+-]?\d{1,3}")


def parse_strengths(text: str) -> List[int]:
    """「-40, -20, 20, 40」を [-40, -20, 0, 20, 40] にする（0 がなければ足す）。"""
    if not isinstance(text, str):
        raise ValueError("強さは文字で指定してください")
    if len(text) > 100:
        raise ValueError("強さの指定が長すぎます（100文字まで）")
    parts = [p for p in _SPLIT.split(text.strip().replace("−", "-").replace("＋", "+")) if p]
    if not parts:
        raise ValueError("強さを1つ以上指定してください（例：-40, -20, 20, 40）")
    values = set()
    for p in parts:
        if not _NUM.fullmatch(p):
            raise ValueError(f"強さは -100〜100 の整数で書いてください：{p[:10]}")
        values.add(check_strength(int(p)))
    values.add(0)
    if len(values) > MAX_VARIANTS:
        raise ValueError(f"比べるのは「元のまま」を入れて {MAX_VARIANTS} 個までです（いまは {len(values)} 個）")
    return sorted(values)


def check_kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"調整の種類は {', '.join(KINDS)} のどれかです")
    return kind


def variant_label(kind: str, strength: int) -> str:
    """「明るさ +20」。強さ 0 は「元のまま」。"""
    check_kind(kind)
    s = check_strength(strength)
    return "元のまま" if s == 0 else f"{PRESETS[kind][1]} {s:+d}"


def check_copies_size(width: int, height: int, count: int) -> None:
    """仮想コピーを作る前に、画素の合計が上限を超えないかを確かめる。"""
    total = width * height * count
    if total > MAX_COPY_PIXELS:
        raise ValueError(f"仮想コピー {count} 枚で {total:,} 画素になり、上限（{MAX_COPY_PIXELS:,}）を超えます。"
                         "数を減らすか、画像を縮めてください")


def auto_columns(count: int) -> int:
    """マスの数から、列の数を決める（1〜3枚は横1列、4は2列、5〜9は3列）。"""
    if count <= 3:
        return count
    return 2 if count == 4 else 3
