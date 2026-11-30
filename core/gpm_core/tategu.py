# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-41：縦書きの文字の並びを整える（縦中横は自動では出さない。GIMP なしで動く）。

- 句読点（、。）と小書き文字を右上に寄せ、縦に 1 文字ずつ並べる位置を計算する
- `[12]` のように角括弧で囲んだ 1〜2 文字だけを縦中横（横並びの 1 セル）にする
- 囲まない数字は自動で縦中横にしない。GIMP 本体の縦書きの仕様そのものは変えない
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from . import text as T

MAX_CHARS = 40
MIN_SIZE = 12
MAX_SIZE = 120
PUNCT_RIGHT_TOP = set("、。，．")
SMALL_KANA = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ")
NOTE = ("結果は目安です。このツールは縦中横を自動では出しません。"
        "`[12]` のように囲んだ 1〜2 文字だけを横に並べ、句読点を右上に寄せただけです。"
        "GIMP 本体の縦書きの仕様そのものは変えません。最後は、自分の目で確かめてください")


class TateguError(ValueError):
    pass


@dataclass(frozen=True)
class Cell:
    text: str
    kind: str    # "char" | "punct" | "small" | "tcy"
    x: int
    y: int
    size: int


def check_size(size: int) -> int:
    size = int(size)
    if size < MIN_SIZE or size > MAX_SIZE:
        raise TateguError(f"文字の大きさは {MIN_SIZE}〜{MAX_SIZE} 画素にしてください")
    return size


def refuse_auto_tcy() -> None:
    raise TateguError("縦中横は自動では出しません。`[12]` のように角括弧で囲んで指定してください")


def refuse_engine() -> None:
    raise TateguError("GIMP 本体の縦書き機能そのものは変えません。文字を 1 つずつ並べるだけです")


def tokenize(raw: str) -> List[Tuple[str, str]]:
    """文字列を (表示文字, 種類) の列に切る。`[xx]` だけを縦中横にする。"""
    try:
        s = T.check_user_text("縦書きの文字", raw, MAX_CHARS, allow_newline=False)
    except T.TextError as e:
        raise TateguError(str(e)) from None
    out: List[Tuple[str, str]] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "[":
            end = s.find("]", i + 1)
            if end < 0:
                raise TateguError("`[` に対応する `]` がありません")
            inner = s[i + 1:end]
            if not (1 <= len(inner) <= 2) or "[" in inner:
                raise TateguError("`[ ]` の中は 1〜2 文字だけにしてください")
            out.append((inner, "tcy"))
            i = end + 1
            continue
        if ch == "]":
            raise TateguError("対になる `[` がない `]` があります")
        if ch in PUNCT_RIGHT_TOP:
            out.append((ch, "punct"))
        elif ch in SMALL_KANA:
            out.append((ch, "small"))
        else:
            out.append((ch, "char"))
        i += 1
    if not out:
        raise TateguError("並べる文字がありません")
    return out


def naive_flat(raw: str, x0: int, y0: int, size: int) -> List[Cell]:
    """失敗の見本：角括弧も句読点も区別せず、1 文字ずつ同じ位置に積む。"""
    size = check_size(size)
    step = int(round(size * 1.15))
    return [Cell(ch, "char", int(x0), int(y0) + i * step, size) for i, ch in enumerate(raw)]


def layout(raw: str, x0: int, y0: int, size: int) -> List[Cell]:
    """縦に 1 列で並べる位置を計算する。"""
    size = check_size(size)
    x0, y0 = int(x0), int(y0)
    if x0 < 0 or y0 < 0:
        raise TateguError("開始の位置は 0 以上にしてください")
    toks = tokenize(raw)
    step = int(round(size * 1.15))
    cells: List[Cell] = []
    for idx, (txt, kind) in enumerate(toks):
        cy = y0 + idx * step
        if kind == "punct":
            # 句読点は升目の右上に寄せる
            cx = x0 + max(2, int(round(size * 0.45)))
            py = cy - max(2, int(round(size * 0.30)))
            cells.append(Cell(txt, kind, cx, max(0, py), size))
        elif kind == "small":
            cx = x0 + max(1, int(round(size * 0.15)))
            py = cy - max(1, int(round(size * 0.10)))
            cells.append(Cell(txt, kind, cx, max(0, py), size))
        elif kind == "tcy":
            # 2 文字の縦中横は少し小さくして同じ幅に収める
            ts = max(10, int(round(size * (0.75 if len(txt) == 2 else 0.90))))
            py = cy + max(0, (size - ts) // 2)
            cells.append(Cell(txt, kind, x0, py, ts))
        else:
            cells.append(Cell(txt, kind, x0, cy, size))
    return cells


def describe(cells: List[Cell]) -> str:
    tcy = sum(1 for c in cells if c.kind == "tcy")
    punct = sum(1 for c in cells if c.kind == "punct")
    return f"{len(cells)} 個（縦中横 {tcy}、句読点 {punct}）を並べる位置を出しました（縦中横は自動では出さない）"
