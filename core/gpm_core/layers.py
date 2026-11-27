# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""レイヤーの名前の整理（core.platform）。標準ライブラリだけで動く。

ステップ1-18（レイヤーパネルの整理）で使う。

- GIMP が自動でつけた名前（「レイヤー」「Layer」「〜のコピー」「〜 #1」など）かどうかを決める
- 中身から、新しい名前を作る（文字のレイヤーは文字から、1色だけなら色から）
- 名前に入れる文字から、制御文字や見えない書式文字を取り除き、長さをそろえる
"""
from __future__ import annotations

import re
import unicodedata

MAX_LAYERS = 2000
MAX_NAME = 40

# GIMP 3.2.8 が新しいレイヤーにつける名前（英語と、同梱の日本語訳 gimp30.mo の訳）。
# 「背景」「Background」は意味のある名前として扱い、変えない。
AUTO_BASE_NAMES = frozenset({
    "Layer", "レイヤー",
    "Pasted Layer", "貼り付けられたレイヤー",
    "Clipboard", "クリップボード",
    "Text Layer", "テキストレイヤー",
    "Layer Group", "レイヤーグループ",
})
# 複製したときにつく「 copy」「 のコピー」、同じ名前が重なったときにつく「 #1」
_SUFFIX = re.compile(r"(?: copy| のコピー| #[0-9]{1,6})$")
_BAD_CATEGORIES = {"Cc", "Cf", "Cs", "Cn"}


def base_name(name: str) -> str:
    """後ろについた「 copy」「 のコピー」「 #1」を、くり返し取る。"""
    prev = None
    while prev != name:
        prev = name
        name = _SUFFIX.sub("", name)
    return name


def is_auto_name(name: str) -> bool:
    """GIMP が自動でつけた名前なら True。人がつけた名前は False（変えない）。"""
    if not isinstance(name, str):
        return False
    b = base_name(name)
    if b in AUTO_BASE_NAMES:
        return True
    return b != name and b == ""          # 「 #1」だけ、のような名前


def clean_label(s: str, limit: int = MAX_NAME) -> str:
    """名前に使う文字にする。制御文字・見えない書式文字（U+202E など）を取り、空白と改行を1つの空白にする。"""
    if not isinstance(s, str):
        return ""
    kept = "".join(" " if ch in "\n\r\t" else ch for ch in s
                   if ch in "\n\r\t" or unicodedata.category(ch) not in _BAD_CATEGORIES)
    kept = " ".join(kept.split())
    if len(kept) > limit:
        kept = kept[:limit - 1] + "…"
    return kept


def text_name(text: str) -> str:
    """文字のレイヤーの新しい名前。空なら空文字（呼んだ側で「空」と扱う）。"""
    body = clean_label(text, MAX_NAME - 3)
    return f"文字：{body}" if body else ""


def fill_name(r: int, g: int, b: int) -> str:
    """1色だけのレイヤーの新しい名前。"""
    for v in (r, g, b):
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 255:
            raise ValueError("色は 0〜255 の整数です")
    return f"ベタ #{r:02X}{g:02X}{b:02X}"


def picture_name(width: int, height: int) -> str:
    """色がいくつもあるレイヤーの新しい名前。"""
    return f"絵 {int(width)}x{int(height)}"
