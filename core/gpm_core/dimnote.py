# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-27：寸法線と色の注記を足す（自動の仕様書にはならない。GIMP なしで動く）。

- 選んだレイヤーの幅・高さと、中央の画素の色（#RRGGBB）を、別レイヤーに寸法線と注記として描く
- 自動の仕様書にはならない。余白の計算も、デザインツールの書き出しでもない
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_SIDE = 4000
MARGIN = 28
INK = (40, 40, 40)
SWATCH = 10

NOTE = ("結果は目安です。このツールは自動の仕様書ではありません。"
        "選んだレイヤーの幅と高さと、中央の画素の色を、寸法線と注記にしただけです。"
        "最後は、自分の目で確かめてください")


class DimNoteError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise DimNoteError("幅と高さは 1 画素以上にしてください")
    if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise DimNoteError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE} まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    """仕様書を書くモデルは使わない。"""
    S.refuse_real_model(path)


def refuse_spec() -> None:
    raise DimNoteError("このツールは、自動の仕様書にはなりません。寸法線と色の注記を足すだけです")


def naive_write_source(path: str, touched: List[str]) -> None:
    """失敗の見本：注記を、元のレイヤーへ書き込もうとする（実際には書かない）。"""
    touched.append(str(path))


def color_hex(r: int, g: int, b: int) -> str:
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


def _put(buf: bytearray, w: int, h: int, x: int, y: int, rgb, a: int = 255) -> None:
    if 0 <= x < w and 0 <= y < h:
        i = (y * w + x) * 4
        buf[i:i + 4] = bytes((rgb[0], rgb[1], rgb[2], a))


def _hline(buf, w, h, x0, x1, y, rgb=INK):
    if x0 > x1:
        x0, x1 = x1, x0
    for x in range(x0, x1 + 1):
        _put(buf, w, h, x, y, rgb)


def _vline(buf, w, h, x, y0, y1, rgb=INK):
    if y0 > y1:
        y0, y1 = y1, y0
    for y in range(y0, y1 + 1):
        _put(buf, w, h, x, y, rgb)


def canvas_size(lw: int, lh: int) -> Tuple[int, int]:
    check_size(lw, lh)
    return check_size(lw + MARGIN * 2, lh + MARGIN * 2)


def paint(lw: int, lh: int, rgb: Tuple[int, int, int]) -> Tuple[bytes, int, int, str]:
    """透明のキャンバスに、レイヤー位置 (MARGIN,MARGIN) を基準とした寸法線と色見本を描く。"""
    cw, ch = canvas_size(lw, lh)
    buf = bytearray(cw * ch * 4)  # 透明
    x0, y0 = MARGIN, MARGIN
    x1, y1 = MARGIN + lw - 1, MARGIN + lh - 1
    # 幅：下の外側
    hy = y1 + 10
    _hline(buf, cw, ch, x0, x1, hy)
    _vline(buf, cw, ch, x0, hy - 3, hy + 3)
    _vline(buf, cw, ch, x1, hy - 3, hy + 3)
    # 高さ：右の外側
    vx = x1 + 10
    _vline(buf, cw, ch, vx, y0, y1)
    _hline(buf, cw, ch, vx - 3, vx + 3, y0)
    _hline(buf, cw, ch, vx - 3, vx + 3, y1)
    # 色見本：左上の余白
    hx = color_hex(*rgb)
    for y in range(6, 6 + SWATCH):
        for x in range(6, 6 + SWATCH):
            _put(buf, cw, ch, x, y, rgb)
    # 見本の枠
    _hline(buf, cw, ch, 5, 5 + SWATCH, 5)
    _hline(buf, cw, ch, 5, 5 + SWATCH, 5 + SWATCH)
    _vline(buf, cw, ch, 5, 5, 5 + SWATCH)
    _vline(buf, cw, ch, 5 + SWATCH, 5, 5 + SWATCH)
    return bytes(buf), cw, ch, hx


def describe(lw: int, lh: int, rgb: Tuple[int, int, int]) -> str:
    return (f"幅 {lw}、高さ {lh}、中央の色 {color_hex(*rgb)}。"
            "自動の仕様書にはならない")
