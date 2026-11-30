# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-42：親文字にルビ（ふりがな）を並べる（読みは自動では引かない。GIMP なしで動く）。

- 使う人が書いた「親文字|よみ」を並べ、親文字の上へ小さい文字を置く位置を計算する
- 辞書や読み推定の部品（SudachiPy・pykakasi など）は入れない。GPL の部品も組み込まない
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from . import text as T

MAX_PAIRS = 20
MAX_LEN = 200
MIN_SIZE = 12
MAX_SIZE = 120
NOTE = ("結果は目安です。このツールは読みを自動では引きません。"
        "使う人が書いた「親文字|よみ」を並べただけです。"
        "辞書や解析のライブラリは使いません。最後は、自分の目で確かめてください")


class RubyError(ValueError):
    pass


@dataclass(frozen=True)
class Pair:
    base: str
    ruby: str


@dataclass(frozen=True)
class Placed:
    text: str
    kind: str    # "base" | "ruby"
    x: int
    y: int
    size: int


def check_size(size: int) -> int:
    size = int(size)
    if size < MIN_SIZE or size > MAX_SIZE:
        raise RubyError(f"親文字の大きさは {MIN_SIZE}〜{MAX_SIZE} 画素にしてください")
    return size


def refuse_dict() -> None:
    raise RubyError("読みを自動で引く辞書（SudachiPy や pykakasi）は使いません。「親文字|よみ」で指定してください")


def parse_pairs(raw: str) -> List[Pair]:
    """「写真|しゃしん、手元|てもと」のように、`、` または `,` 区切りで読む。"""
    try:
        s = T.check_user_text("ルビの組", raw, MAX_LEN, allow_newline=False)
    except T.TextError as e:
        raise RubyError(str(e)) from None
    parts = [p.strip() for p in s.replace("、", ",").split(",") if p.strip()]
    if not parts:
        raise RubyError("「親文字|よみ」の形で 1 つ以上書いてください")
    if len(parts) > MAX_PAIRS:
        raise RubyError(f"組が多すぎます（{MAX_PAIRS} 組まで）")
    pairs: List[Pair] = []
    for p in parts:
        if "|" in p:
            base, ruby = p.split("|", 1)
            base, ruby = base.strip(), ruby.strip()
            if not base:
                raise RubyError("親文字が空の組があります")
            pairs.append(Pair(base, ruby))
        else:
            pairs.append(Pair(p, ""))
    return pairs


def naive_overlap(pairs: Sequence[Pair], x0: int, y0: int, base_size: int) -> List[Placed]:
    """失敗の見本：ルビを親文字の上へ逃がさず、同じ高さに重ねる。"""
    base_size = check_size(base_size)
    rsize = max(8, base_size // 2)
    out: List[Placed] = []
    cx = int(x0)
    for p in pairs:
        out.append(Placed(p.base, "base", cx, int(y0), base_size))
        if p.ruby:
            out.append(Placed(p.ruby, "ruby", cx, int(y0), rsize))
        cx += len(p.base) * base_size
    return out


def layout_measured(pairs: Sequence[Pair], widths: Sequence[Tuple[int, int]],
                    x0: int, y0: int, base_size: int) -> List[Placed]:
    """実測した (親文字の幅, ルビの幅) を使って、横に並べて中央にルビを置く。"""
    base_size = check_size(base_size)
    x0, y0 = int(x0), int(y0)
    if x0 < 0 or y0 < 0:
        raise RubyError("開始の位置は 0 以上にしてください")
    if len(pairs) != len(widths):
        raise RubyError("組と幅の数が合いません")
    rsize = max(8, base_size // 2)
    gap = max(2, base_size // 6)
    ruby_y = max(0, y0 - rsize - gap)
    cx = x0
    out: List[Placed] = []
    for p, (bw, rw) in zip(pairs, widths):
        bw = max(1, int(bw))
        rw = max(0, int(rw))
        slot = max(bw, rw)
        bx = cx + (slot - bw) // 2
        out.append(Placed(p.base, "base", bx, y0, base_size))
        if p.ruby:
            rx = cx + (slot - rw) // 2
            out.append(Placed(p.ruby, "ruby", rx, ruby_y, rsize))
        cx += slot + max(2, base_size // 8)
    return out


def describe(pairs: Sequence[Pair]) -> str:
    with_ruby = sum(1 for p in pairs if p.ruby)
    return f"{len(pairs)} 組（ルビあり {with_ruby}）を並べる位置を出しました（読みは自動では引かない）"
