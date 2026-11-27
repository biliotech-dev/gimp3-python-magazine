# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""フリマ出品画像セット（正方形・明るさ・傷のアップ枠）の計算（core.recipe）。標準ライブラリだけで動く。

ステップ2-11 で使う。GIMP の中で塗る処理は、プラグインの側に置く。

- 正方形にする：余白を足す（pad。最初の値）／真ん中を切る（crop）。切るときは、切れる幅を先に知らせる
- 明るさ：-50〜50。白く飛んだ画素（R・G・B が全部 250 以上）の割合を、前後で数えて毎回見せる。
  5 ポイント以上増えたら、気をつける文も出す（T17）
- 傷のアップ：選択範囲のまわりを、丸い窓に拡大して、反対側の角に置く。元の場所にも丸い印をつける
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

from .paper import contain_size, cover_size

SIZES = (720, 1080, 1200)
SIZE_NAMES = {720: "720px（メルカリのコラムの目安）", 1080: "1080px", 1200: "1200px"}
FITS = ("pad", "crop")
FIT_NAMES = {"pad": "余白を足す（切らない）", "crop": "真ん中を切る"}
MAX_SIDE = 8000
WHITE = 250                 # これ以上（R・G・B とも）を「白く飛んだ」とみなす
CLIP_WARN = 5.0             # 白く飛んだ画素が、これだけ（% の差。ポイント）増えたら知らせる
INSET = 0.42                # アップの丸い窓の直径（1 辺に対する割合）
RING = "#E53935"
MIN_ZOOM = 1.5
MAX_ZOOM = 8.0
MAX_SRC_ZOOM = 4.0          # 元の写真の 1px を、窓の中で何 px までに広げるか（広げすぎるとぼやける）


class FleaError(ValueError):
    """設定が決まりに合わないときのエラー。"""


@dataclass
class Square:
    size: int
    w: int                  # 縮めたあとの画像の大きさ
    h: int
    x: int                  # 正方形の中での位置（crop では負になる）
    y: int
    scale: float            # 元の 1px が、正方形で何 px か
    cut_x: int              # 切れる幅（元の画像の px。左右それぞれ）
    cut_y: int


def check_size(size) -> int:
    if size not in SIZES:
        raise FleaError(f"大きさは {', '.join(map(str, SIZES))} のどれかです")
    return size


def plan_square(src_w: int, src_h: int, size: int, fit: str = "pad") -> Square:
    if fit not in FITS:
        raise FleaError("正方形のしかたが正しくありません")
    check_size(size)
    if not (1 <= src_w <= MAX_SIDE and 1 <= src_h <= MAX_SIDE):
        raise FleaError(f"写真の縦横は {MAX_SIDE}px までです")
    if fit == "pad":
        w, h, x, y = contain_size(src_w, src_h, size, size)
        cut_x = cut_y = 0
    else:
        w, h, x, y = cover_size(src_w, src_h, size, size)
    k = w / src_w
    if fit == "crop":
        cut_x = math.ceil(-x / k) if x < 0 else 0
        cut_y = math.ceil(-y / k) if y < 0 else 0
    return Square(size, w, h, x, y, k, cut_x, cut_y)


def check_brightness(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not -50 <= v <= 50:
        raise FleaError("明るさは -50〜50 です")
    return v


def white_ratio(rgb: bytes, step: int = 3) -> float:
    """R'G'B' u8 の並び（step バイトごと）のうち、R・G・B が全部 WHITE 以上の画素の割合（%）。"""
    n = len(rgb) // step
    if n == 0:
        return 0.0
    hit = 0
    for i in range(0, n * step, step):
        if rgb[i] >= WHITE and rgb[i + 1] >= WHITE and rgb[i + 2] >= WHITE:
            hit += 1
    return 100.0 * hit / n


def clip_note(before: float, after: float) -> Optional[str]:
    if after - before >= CLIP_WARN:
        return (f"白く飛んだところが {before:.1f}% → {after:.1f}% に増えました。"
                "白い商品の形や傷が見えにくくなっていないか、確かめてください")
    return None


@dataclass
class Closeup:
    d: int                  # 丸い窓の直径（正方形の px）
    ix: int                 # 窓の左上（正方形の中）
    iy: int
    zoom: float             # 正方形の中の大きさに対して、何倍に見せるか
    cx: float               # 傷の真ん中（正方形の中）
    cy: float
    mark_r: int             # 元の場所の丸い印の半径
    ring: int               # 線の太さ


def plan_closeup(sq: Square, sel: Tuple[int, int, int, int], zoom: float = 0.0) -> Closeup:
    """選択範囲 (x, y, w, h)（元の画像の px）から、アップの窓と印の位置を決める。zoom 0 は自動。"""
    x, y, w, h = sel
    if w <= 0 or h <= 0:
        raise FleaError("傷のところを、選択範囲で囲んでください")
    k = sq.scale
    cx, cy = sq.x + (x + w / 2) * k, sq.y + (y + h / 2) * k
    if not (0 <= cx < sq.size and 0 <= cy < sq.size):
        raise FleaError("選んだところが、正方形の外（切れる側）にあります。「余白を足す」にしてください")
    d = round(sq.size * INSET)
    span = max(w, h) * k                       # 傷の大きさ（正方形の中の px）
    if zoom == 0.0:
        zoom = min(MAX_ZOOM, d * 0.7 / max(span, 1.0))
    if zoom < MIN_ZOOM:
        raise FleaError(f"選んだところが大きすぎて、アップになりません（元の写真の {zoom * k:.1f} 倍）。傷のまわりだけを囲んでください")
    zoom = min(zoom, MAX_ZOOM, MAX_SRC_ZOOM / k)
    if zoom < MIN_ZOOM:
        raise FleaError("元の写真が小さくて、ぼやけずにアップにできません。大きな写真を使ってください")
    m = round(sq.size * 0.03)
    ix = m if cx > sq.size / 2 else sq.size - d - m        # 傷と反対側の角に置く
    iy = m if cy > sq.size / 2 else sq.size - d - m
    ring = max(3, round(sq.size / 200))
    mark_r = max(round(span / 2 * 1.4) + ring, 10)
    return Closeup(d, ix, iy, zoom, cx, cy, mark_r, ring)


def describe(sq: Square, fit: str) -> str:
    s = f"{sq.size}x{sq.size}・{FIT_NAMES[fit]}"
    if sq.cut_x or sq.cut_y:
        s += f"（元の写真の 左右 {sq.cut_x}px・上下 {sq.cut_y}px が切れます）"
    return s


def check_color(s) -> str:
    from .text import check_color as _c
    try:
        return _c(s)
    except ValueError:
        raise FleaError("余白の色は #RRGGBB の形（例：#FFFFFF）で書いてください") from None
