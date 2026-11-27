# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-22：枠に合わせて文字の大きさを決める（Photoshop の Dynamic Text の代わり。GIMP なしで動く部分）。

- 折り返しは自分でする。日本語は 1 文字ずつ、英語は単語ずつ。行の頭に「、。」」などを置かない（追い出し）
- 大きさは二分探索で探す。収まるかどうかは、呼ぶ側の関数（GIMP では本物の文字レイヤー）で決める
- 文字の幅は、1 文字ずつ足さず、行ごとにまとめて測る（足すと、つめ・ペアカーニングの分ずれる）
"""
from __future__ import annotations

import math
import re
from typing import Callable, List, Optional, Tuple

MAX_CHARS = 1000            # 1 つのレイヤーの文字数
MAX_LINES = 200
MIN_SIZE, MAX_SIZE = 4, 1000
MIN_BOX = 8                 # 枠の 1 辺の画素
NO_START = "‐–゠、。，．,.・：；:;？！?!ー〜）)」』】〕〉》”’ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ…‥々ゝゞヽヾ"
NO_END = "（(「『【〔〈《“‘"
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’\-]*|[ \t]+|.", re.S)


class FitError(ValueError):
    pass


def check_text(text) -> str:
    if not isinstance(text, str) or not text.strip():
        raise FitError("文字がありません")
    if len(text) > MAX_CHARS:
        raise FitError(f"文字が多すぎます（{len(text)} 文字。{MAX_CHARS} 文字まで）")
    return text


def check_sizes(lo: int, hi: int) -> Tuple[int, int]:
    for v in (lo, hi):
        if not isinstance(v, int) or isinstance(v, bool) or not MIN_SIZE <= v <= MAX_SIZE:
            raise FitError(f"文字の大きさは {MIN_SIZE}〜{MAX_SIZE} です")
    if lo > hi:
        raise FitError("いちばん小さい大きさが、いちばん大きい大きさより大きくなっています")
    return lo, hi


def check_box(w: int, h: int) -> Tuple[int, int]:
    if w < MIN_BOX or h < MIN_BOX:
        raise FitError(f"枠が小さすぎます（{w}×{h}。1 辺 {MIN_BOX} 画素から）")
    return w, h


def tokens(paragraph: str) -> List[str]:
    """折り返してよい単位に分ける。英数字は単語ごと、それ以外は 1 文字ずつ、空白はまとめて 1 つ。"""
    return _TOKEN.findall(paragraph)


def _join(toks: List[str]) -> str:
    return "".join(toks).strip(" \t")


def wrap(text: str, width: float, measure: Callable[[str], float], kinsoku: bool = True
         ) -> Tuple[List[str], bool]:
    """幅 width に収まるように折り返す。（行のリスト, 単語の途中で切ったか）を返す。"""
    lines: List[str] = []
    broke = False
    for para in text.split("\n"):
        queue = tokens(para)
        cur: List[str] = []
        i = 0
        while i < len(queue):
            tok = queue[i]
            if not cur and not tok.strip():
                i += 1                                   # 行の頭の空白は捨てる
                continue
            if measure(_join(cur + [tok])) <= width:
                cur.append(tok)
                i += 1
                continue
            if not cur:                                  # 1 単語が枠より長い：1 文字ずつに分ける
                if len(tok) == 1:
                    cur.append(tok)                      # 1 文字でも入らないときは、そのまま置く（呼ぶ側で収まらないと分かる）
                    i += 1
                    continue
                queue[i:i + 1] = list(tok)
                broke = True
                continue
            nxt: List[str] = []
            if tok.strip():
                nxt.append(tok)
            if kinsoku:                                  # 追い出し：行の頭の「。」や、行の終わりの「（」をなくす
                while len(cur) > 1 and ((nxt and nxt[0][0] in NO_START) or cur[-1][-1] in NO_END):
                    nxt.insert(0, cur.pop())
                    while len(cur) > 1 and not cur[-1].strip():
                        cur.pop()
            lines.append(_join(cur))
            cur = nxt
            i += 1
            if len(lines) > MAX_LINES:
                raise FitError(f"行が多すぎます（{MAX_LINES} 行まで）")
        lines.append(_join(cur))
    return lines, broke


def bad_starts(lines: List[str]) -> List[int]:
    """行の頭に「、。」」などがある行の番号（1 から）。"""
    return [n for n, s in enumerate(lines, 1) if n > 1 and s[:1] in NO_START]


def search(fits: Callable[[int], bool], lo: int, hi: int) -> Tuple[Optional[int], int]:
    """fits(size) が True になる、いちばん大きい size を二分探索で探す。（size か None, 試した回数）。"""
    check_sizes(lo, hi)
    tries = 0
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        tries += 1
        if fits(mid):
            best, lo = mid, mid + 1
        else:
            hi = mid - 1
    return best, tries


def max_tries(lo: int, hi: int) -> int:
    return math.floor(math.log2(hi - lo + 1)) + 1


def describe(size: int, lines: List[str], box: Tuple[int, int]) -> str:
    return f"文字の大きさ {size}px・{len(lines)} 行で、枠 {box[0]}×{box[1]} に収めました"
