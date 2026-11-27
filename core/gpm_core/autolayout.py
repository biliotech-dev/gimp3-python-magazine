# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-38：オートレイアウト（文字の長さに合わせて、背景の帯やボタンを伸び縮みさせる。GIMP なしで動く部分）。

決まり
- 1 つのまとまりは、レイヤーグループ 1 つ。中に文字レイヤー 1 つと、帯のベクターレイヤー 1 つ（ほかは入れない）
- 横の長さは、文字のインク（画素の入っているところ）で測る。文字の枠の幅は使わない（枠を固定すると、文字が短くても広いまま）
- 縦の長さは、文字レイヤーの高さ（行の高さ）で測る。「高さをそろえる」なら、選んだまとまりのいちばん高いものにそろえる
- 帯の動かない点（基準）は left（左の端）・center（真ん中）・right（右の端）。縦は帯の真ん中を動かさない
- 文字は、基準と同じ寄せかたで帯の中に置く（left は左の余白、center は真ん中、right は右の余白）
- 帯の形は、3-23 の角丸長方形（core.shapes）で描き直す
- 上限：余白 0〜200、いちばん小さい幅 0〜4000、文字 500 文字・まとまり 100 個まで。帯が画像からはみ出すなら、そのまとまりは動かさない
"""
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from . import safety

ANCHORS = ("left", "center", "right")
MAX_GROUPS = 100
MAX_TEXT = 500
PAD = (0, 200)
MIN_W = (0, 4000)

Box = Tuple[int, int, int, int]          # (x, y, 幅, 高さ)


class LayoutError(ValueError):
    pass


def _int(name: str, v, lo: int, hi: int) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise LayoutError(f"{name}は {lo}〜{hi} です")
    return v


def check_params(pad_x: int, pad_y: int, min_w: int, anchor: str) -> None:
    _int("左右の余白", pad_x, *PAD)
    _int("上下の余白", pad_y, *PAD)
    _int("いちばん小さい幅", min_w, *MIN_W)
    if anchor not in ANCHORS:
        raise LayoutError("基準は left（左の端）・center（真ん中）・right（右の端）です")


def check_text(text: str) -> str:
    t = text or ""
    if len(t) > MAX_TEXT:
        raise LayoutError(f"文字が長すぎます（{len(t)} 文字。{MAX_TEXT} 文字まで）")
    if safety.looks_empty(t):
        raise LayoutError("文字が空です")
    return t


def ink_span(alpha: bytes, width: int, height: int) -> Optional[Tuple[int, int]]:
    """文字レイヤーの透明度（1 画素 1 バイト）から、インクのある横の範囲 (左, 右の次)。なければ None。"""
    if len(alpha) != width * height:
        raise LayoutError("画素の数が合いません")
    cols = [False] * width
    for y in range(height):
        row = alpha[y * width:(y + 1) * width]
        for x, a in enumerate(row):
            if a:
                cols[x] = True
    xs = [x for x, c in enumerate(cols) if c]
    return (xs[0], xs[-1] + 1) if xs else None


def layout(band: Box, ink_w: int, line_h: int, pad_x: int, pad_y: int, anchor: str,
           min_w: int = 0, height: Optional[int] = None) -> Tuple[Box, Tuple[int, int]]:
    """新しい帯 (x, y, 幅, 高さ) と、文字のインクの左上を置く位置 (x, y)。"""
    check_params(pad_x, pad_y, min_w, anchor)
    bx, by, bw, bh = band
    w = max(ink_w + 2 * pad_x, min_w)
    h = height if height is not None else line_h + 2 * pad_y
    try:
        safety.check_image_size(max(w, 1), max(h, 1))
    except safety.ImageTooLargeError as e:
        raise LayoutError(f"帯が大きすぎます（{e}）") from None
    if anchor == "left":
        x = bx
    elif anchor == "right":
        x = bx + bw - w
    else:
        x = bx + (bw - w) // 2
    y = by + (bh - h) // 2
    if anchor == "left":
        tx = x + pad_x
    elif anchor == "right":
        tx = x + w - pad_x - ink_w
    else:
        tx = x + (w - ink_w) // 2
    ty = y + (h - line_h) // 2
    return (x, y, w, h), (tx, ty)


def outside(box: Box, canvas_w: int, canvas_h: int) -> bool:
    x, y, w, h = box
    return x < 0 or y < 0 or x + w > canvas_w or y + h > canvas_h


def common_height(line_hs: Sequence[int], pad_y: int) -> int:
    """「高さをそろえる」とき：いちばん高い行に合わせる。"""
    if not line_hs:
        raise LayoutError("まとまりがありません")
    return max(line_hs) + 2 * pad_y
