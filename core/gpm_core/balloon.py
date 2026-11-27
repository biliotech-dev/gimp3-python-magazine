# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-45：フキダシと縦書きのセリフの計算（core.text）。標準ライブラリだけで動く。

GIMP を呼ぶ前に、セリフの文字を確かめ、フキダシの楕円の大きさと、しっぽの三角の位置を決める。

- セリフの改行は、改行の文字か「／」で書く（GIMP のダイアログの 1 行の欄でも書けるように）
- 縦書きでは、1 行目がいちばん右の列になる（右から左へ読む）
- 楕円は、文字の四角の外の角が中に入る大きさにする（四角と同じ大きさの楕円では、角がはみ出す）
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple

from . import text as _text

MAX_CHARS, MAX_LINES = 120, 8
SIZE = (8, 400, 40)                  # 文字の大きさ（px）
PAD = 0.3                            # 楕円と文字の間（文字の大きさに対する割合）
SHAPES = {"ellipse": "楕円", "box": "角の丸い四角"}
TAILS = {"none": "なし", "down": "下", "down-left": "左下", "down-right": "右下"}
BREAK = "／"


class BalloonError(ValueError):
    pass


def lines_of(s) -> List[str]:
    """セリフを行に分ける。「／」も改行として読む。空の行・長すぎ・制御文字は断る。"""
    try:
        s = _text.check_user_text("セリフ", s, MAX_CHARS, allow_newline=True)
    except _text.TextError as e:
        raise BalloonError(str(e)) from None
    rows = [r.strip() for r in s.replace("\r\n", "\n").replace(BREAK, "\n").split("\n")]
    rows = [r for r in rows if r]
    if not rows:
        raise BalloonError("セリフが空です")
    if len(rows) > MAX_LINES:
        raise BalloonError(f"セリフは {MAX_LINES} 行までです（いまは {len(rows)} 行）")
    return rows


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


def balloon_box(cx: float, cy: float, tw: int, th: int, size: int, shape: str) -> Box:
    """文字の四角（tw×th）を中に入れるフキダシの四角。楕円は √2 倍（四角の角が楕円の上にくる）＋すき間。"""
    if shape not in SHAPES:
        raise BalloonError("フキダシの形は 楕円・角の丸い四角 から選んでください")
    pad = 2 * round(size * PAD)
    k = math.sqrt(2) if shape == "ellipse" else 1.0
    w, h = math.ceil(tw * k) + pad, math.ceil(th * k) + pad
    return Box(round(cx - w / 2), round(cy - h / 2), w, h)


def tail_points(b: Box, tail: str, size: int) -> List[float]:
    """しっぽの三角（x0, y0, x1, y1, x2, y2）。付け根はフキダシの下の辺の少し内側、先は下へ。"""
    if tail not in TAILS:
        raise BalloonError("しっぽの向きは なし・下・左下・右下 から選んでください")
    if tail == "none":
        return []
    cx, bottom = b.x + b.w / 2, b.y + b.h
    half = max(4.0, b.w * 0.08)
    side = {"down": 0, "down-left": -1, "down-right": 1}[tail]
    base_x = cx + side * 0.2 * b.w
    base_y = bottom - max(3.0, b.h * 0.12)          # 楕円の中に少し入れて、すき間を作らない
    tip = (base_x + side * max(float(size), b.w * 0.3), bottom + max(size * 1.2, b.h * 0.3))
    return [base_x - half, base_y, base_x + half, base_y, tip[0], tip[1]]


def outer(b: Box, pts: List[float]) -> Box:
    """フキダシとしっぽを合わせた四角。"""
    xs = [b.x, b.x + b.w] + pts[0::2]
    ys = [b.y, b.y + b.h] + pts[1::2]
    x0, y0 = math.floor(min(xs)), math.floor(min(ys))
    return Box(x0, y0, math.ceil(max(xs)) - x0, math.ceil(max(ys)) - y0)


def inside_ellipse(px: float, py: float, b: Box) -> bool:
    a, c = b.w / 2, b.h / 2
    return ((px - (b.x + a)) / a) ** 2 + ((py - (b.y + c)) / c) ** 2 <= 1.0


def line_px(size: int, line: int = 0) -> int:
    """フキダシの線の太さ。0 なら文字の大きさの 1/16（1〜20px）。"""
    if line:
        if isinstance(line, bool) or not isinstance(line, int) or not 1 <= line <= 20:
            raise BalloonError("線の太さは 1〜20px です")
        return line
    return max(1, min(20, round(size / 16)))


def check_size(size) -> int:
    if isinstance(size, bool) or not isinstance(size, int) or not SIZE[0] <= size <= SIZE[1]:
        raise BalloonError(f"文字の大きさは {SIZE[0]}〜{SIZE[1]}px です")
    return size


def layer_name(rows: List[str]) -> str:
    head = "".join(rows)
    return "フキダシ：" + (head[:12] + "…" if len(head) > 12 else head)


def off_image(o: Box, W: int, H: int) -> bool:
    return o.x < 0 or o.y < 0 or o.x + o.w > W or o.y + o.h > H
