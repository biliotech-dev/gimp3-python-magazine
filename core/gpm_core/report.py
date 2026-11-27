# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""処理の結果を CSV に書く。Excel などで開いても安全なようにする。

セルが = + - @ で始まると、表計算ソフトが式として動かすことがある（CSV インジェクション）。
ファイル名に仕込まれた式が動かないよう、先頭に ' をつける。

safe_cell の決まり（ステップ1-22 のレビューで直した）
1. 改行（CR・LF）と NUL は、空白に置き換える
2. 先頭の空白（タブ・全角の空白などの空白文字と、ゼロ幅の見えない文字）を飛ばした、最初の文字を見る
3. その文字が = + - @、全角の ＝ ＋ － ＠、マイナス記号（U+2212）、小さい ﹦ ﹢ ﹣ なら、先頭に ' をつける
4. ただし、飛ばしたあとが -26.57 のような、ただの数（半角のマイナスと数字と小数点だけ）なら、そのまま
   （' をつけると、表計算ソフトで数ではなく文字になり、並べ替えや計算がずれる）
5. 元の値がタブ・CR・LF で始まるときも、先頭に ' をつける（OWASP が挙げる始まり）
万能の無害化はない（OWASP）。信用できない CSV は、表計算ソフトで開くときに注意する。
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Iterable, Sequence

_DANGEROUS_START = ("=", "+", "-", "@",
                    "\uFF1D", "\uFF0B", "\uFF0D", "\uFF20",   # ＝ ＋ － ＠
                    "\u2212",                                  # − マイナス記号
                    "\uFE66", "\uFE62", "\uFE63")                # ﹦ ﹢ ﹣
_RAW_START = ("\t", "\r", "\n")
_INVISIBLE = "\u200b\u200c\u200d\u2060\ufeff"
_PLAIN_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _skip_blank(text: str) -> str:
    i = 0
    while i < len(text) and (text[i].isspace() or text[i] in _INVISIBLE):
        i += 1
    return text[i:]


def safe_cell(value) -> str:
    raw = "" if value is None else str(value)
    text = raw.replace("\r", " ").replace("\n", " ").replace("\x00", " ")
    head = _skip_blank(text)
    risky = head.startswith(_DANGEROUS_START) and not _PLAIN_NUMBER.fullmatch(head)
    if risky or raw.startswith(_RAW_START):
        text = "'" + text
    return text


def write_report(path: Path, header: Sequence[str], rows: Iterable[Sequence]) -> None:
    """予約済みの path（export.reserve_output で作ったもの）に書く。"""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([safe_cell(h) for h in header])
        for row in rows:
            w.writerow([safe_cell(c) for c in row])
