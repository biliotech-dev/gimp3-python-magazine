# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-42：リピート柄（ハーフドロップ・ハーフブリック）を作って確かめる（GIMP なしで動く部分）。

Illustrator のパターンオプションの「レンガ（縦）」「レンガ（横）」の代わり。
- 1 枚の柄（タイル）から、ふつうの並べかた（グリッド）で敷きつめられる「柄の単位」を作る
  ハーフドロップ（列ごとに縦へ半分ずらす）は 幅 2 倍、ハーフブリック（行ごとに横へ半分ずらす）は 高さ 2 倍になる
- ずらした列（行）のはみ出す分は、反対側に回す（回さないと、すき間ができる）
- 継ぎ目の確かめは、ずらす量の分だけ相手の端をずらしてくらべる（ステップ2-8 の seamless を使う）
"""
from __future__ import annotations

from typing import List, Tuple

LAYOUTS = ("grid", "half_drop", "half_brick")
LAYOUT_TEXT = {"grid": "ふつうの並び（グリッド）", "half_drop": "ハーフドロップ（列ごとに縦へ半分ずらす）",
               "half_brick": "ハーフブリック（行ごとに横へ半分ずらす）"}
MIN_SIDE, MAX_SIDE = 8, 1000        # 柄の単位は最大 2000、3×3 の確かめは最大 6000×3000


class RepeatError(ValueError):
    pass


def check(layout: str, w: int, h: int) -> None:
    if layout not in LAYOUTS:
        raise RepeatError(f"並べかたは {'・'.join(LAYOUTS)} のどれかです")
    if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
        raise RepeatError(f"柄の大きさは、縦横とも {MIN_SIDE}〜{MAX_SIDE}px です（いまは {w}×{h}）。大きいときは、縮めた複製で作ってください")


def shift_of(layout: str, w: int, h: int) -> int:
    """ずらす量（px）。ハーフドロップは高さの半分、ハーフブリックは幅の半分（割り切れなければ切り捨て）。"""
    check(layout, w, h)
    return {"grid": 0, "half_drop": h // 2, "half_brick": w // 2}[layout]


def unit_size(layout: str, w: int, h: int) -> Tuple[int, int]:
    check(layout, w, h)
    return {"grid": (w, h), "half_drop": (2 * w, h), "half_brick": (w, 2 * h)}[layout]


def pieces(layout: str, w: int, h: int) -> List[Tuple[int, int]]:
    """柄の単位の中に、柄を置く左上の位置。単位の外にはみ出した分は切る（GIMP では、画像の大きさで切ってまとめる）。"""
    d = shift_of(layout, w, h)
    if layout == "grid":
        return [(0, 0)]
    if layout == "half_drop":
        return [(0, 0), (w, d), (w, d - h)]           # 2 列目：下へ d ずらし、下にはみ出す分を上に回す
    return [(0, 0), (d, h), (d - w, h)]               # 2 行目：右へ d ずらし、右にはみ出す分を左に回す


def notes(layout: str, w: int, h: int) -> List[str]:
    out = []
    if layout == "half_drop" and h % 2:
        out.append(f"高さ {h}px は 2 で割り切れないので、ずらす量は {h // 2}px です（ちょうど半分ではありません）")
    if layout == "half_brick" and w % 2:
        out.append(f"幅 {w}px は 2 で割り切れないので、ずらす量は {w // 2}px です（ちょうど半分ではありません）")
    return out


def roll(line: bytes, n: int, bpp: int = 4) -> bytes:
    """1 本の画素を n 画素ぶん先へ回す（roll(x, 1) の 0 番目は、もとの最後の画素）。"""
    k = len(line) // bpp
    if k == 0:
        return line
    n %= k
    return line[-n * bpp:] + line[:-n * bpp] if n else line


def seam_pairs(layout: str, w: int, h: int) -> Tuple[int, int]:
    """となりの柄の端を、いくつ回してくらべるか（左右の継ぎ目, 上下の継ぎ目）。
    ハーフドロップでは、右どなりの柄が下へ d ずれているので、右端の y と左端の y - d がとなり合う。"""
    d = shift_of(layout, w, h)
    return {"grid": (0, 0), "half_drop": (d, 0), "half_brick": (0, d)}[layout]
