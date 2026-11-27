# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-26：ガイドの位置で画像を切り、切った画像を並べる HTML を作る（GIMP なしで動く部分）。

- ガイドの位置は、重なり・画像の端（0 と幅）・画像の外を除いて、小さい順に並べる
- 切った画像の名前は「名前_r01_c02.png」。行と列の番号は 0 で桁をそろえる（ファイルの一覧で順に並ぶ）
- HTML は表ではなく CSS のグリッドで並べる。文字は全部エスケープし、画像の場所は URL の形にする
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from typing import List, Sequence, Tuple
from urllib.parse import quote

MAX_GUIDES = 100           # 縦・横それぞれ
MAX_SLICES = 400
MAX_TITLE = 120
IMAGE_DIR = "images"


class SliceError(ValueError):
    pass


@dataclass(frozen=True)
class Piece:
    row: int
    col: int
    x: int
    y: int
    w: int
    h: int


def edges(positions: Sequence[int], size: int) -> List[int]:
    """ガイドの位置から、切る場所（0 と size を含む）を作る。重なり・端・外は除く。"""
    if len(positions) > MAX_GUIDES:
        raise SliceError(f"ガイドは縦・横それぞれ {MAX_GUIDES} 本までです（{len(positions)} 本あります）")
    inner = sorted({int(p) for p in positions if 0 < int(p) < size})
    return [0] + inner + [size]


def pieces(xs: Sequence[int], ys: Sequence[int]) -> List[Piece]:
    rows, cols = len(ys) - 1, len(xs) - 1
    if rows * cols > MAX_SLICES:
        raise SliceError(f"切った画像が多すぎます（{cols}×{rows}＝{rows * cols} 枚。{MAX_SLICES} 枚まで）")
    return [Piece(r + 1, c + 1, xs[c], ys[r], xs[c + 1] - xs[c], ys[r + 1] - ys[r])
            for r in range(rows) for c in range(cols)]


def piece_name(stem: str, p: Piece, rows: int, cols: int, ext: str) -> str:
    wr, wc = max(2, len(str(rows))), max(2, len(str(cols)))
    return f"{stem}_r{p.row:0{wr}d}_c{p.col:0{wc}d}{ext}"


def src_of(name: str) -> str:
    """HTML の src に入れる形。「#」「?」「%」・空白・日本語も、URL として正しく読めるようにする。"""
    return html.escape(quote(f"{IMAGE_DIR}/{name}", safe="/"), quote=True)


def page(title: str, xs: Sequence[int], ys: Sequence[int], names: Sequence[str], ps: Sequence[Piece]) -> str:
    """切った画像を、元の並びのまま CSS のグリッドで並べる HTML。スクリプトは入れない。"""
    t = html.escape(title[:MAX_TITLE], quote=True)
    colw = " ".join(f"{xs[i + 1] - xs[i]}px" for i in range(len(xs) - 1))
    roww = " ".join(f"{ys[i + 1] - ys[i]}px" for i in range(len(ys) - 1))
    imgs = "\n".join(f'<img src="{src_of(n)}" width="{p.w}" height="{p.h}" alt="">' for n, p in zip(names, ps))
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<style>
.gpm-slices {{ display: grid; grid-template-columns: {colw}; grid-template-rows: {roww}; width: {xs[-1]}px; }}
.gpm-slices img {{ display: block; }}
</style>
</head>
<body>
<div class="gpm-slices" role="img" aria-label="{t}">
{imgs}
</div>
</body>
</html>
"""


def describe(xs: Sequence[int], ys: Sequence[int]) -> str:
    cols, rows = len(xs) - 1, len(ys) - 1
    return f"ガイドで 横 {cols} 列 × 縦 {rows} 行の {cols * rows} 枚に切りました"


def dropped(positions: Sequence[int], size: int) -> Tuple[int, int]:
    """(重なって捨てた本数, 端か外で捨てた本数)。"""
    inside = [int(p) for p in positions if 0 < int(p) < size]
    return len(inside) - len(set(inside)), len(positions) - len(inside)
