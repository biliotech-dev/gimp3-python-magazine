# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-35：ほぼ水平・垂直の線をそろえる（間取りの清書にはならない。GIMP なしで動く）。

- 暗い不透明な線のうち、ほぼ水平・垂直の塊だけを、1 画素の直線にそろえる
- ななめの線や記号は、そのまま残す。間取りの清書にはならない
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
INK = 80
NOTE = ("結果は目安です。このツールは間取りの清書ではありません。"
        "ほぼ水平・垂直の暗い線を、1 画素の直線にそろえただけです。"
        "壁やドアの記号は足しません。最後は、自分の目で確かめてください")


class AxisSnapError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise AxisSnapError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise AxisSnapError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_plan() -> None:
    raise AxisSnapError("このツールは、間取りの清書にはなりません。ほぼ水平・垂直の線をそろえるだけです")


def naive_threshold(data: bytes, w: int, h: int, thresh: int = INK) -> bytes:
    """失敗の見本：そろえず、暗いところを全部塗る。"""
    check_size(w, h)
    out = bytearray(w * h * 4)
    for i in range(w * h):
        r, g, b, a = data[i * 4:i * 4 + 4]
        if a >= 128 and (r * 3 + g * 6 + b) // 10 <= thresh:
            out[i * 4:i * 4 + 4] = bytes((40, 40, 40, 255))
        else:
            out[i * 4:i * 4 + 4] = bytes((0, 0, 0, 0))
    return bytes(out)


def _is_ink(data: bytes, i: int, thresh: int) -> bool:
    r, g, b, a = data[i * 4:i * 4 + 4]
    return a >= 128 and (r * 3 + g * 6 + b) // 10 <= thresh


def _components(mask: bytearray, w: int, h: int) -> List[List[int]]:
    seen = bytearray(w * h)
    comps: List[List[int]] = []
    for i, v in enumerate(mask):
        if not v or seen[i]:
            continue
        stack = [i]
        seen[i] = 1
        cur = [i]
        while stack:
            p = stack.pop()
            x, y = p % w, p // w
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h:
                    q = ny * w + nx
                    if mask[q] and not seen[q]:
                        seen[q] = 1
                        stack.append(q)
                        cur.append(q)
        comps.append(cur)
    return comps


def snap(data: bytes, w: int, h: int, thresh: int = INK, tol: int = 2) -> Tuple[bytes, int, int]:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise AxisSnapError("画素の数が合いません")
    if not (1 <= thresh <= 200):
        raise AxisSnapError("しきい値は 1〜200 にしてください")
    if not (0 <= tol <= 4):
        raise AxisSnapError("ゆるさは 0〜4 にしてください")
    mask = bytearray(w * h)
    n_ink = 0
    for i in range(w * h):
        if _is_ink(data, i, thresh):
            mask[i] = 1
            n_ink += 1
    if n_ink == 0:
        raise AxisSnapError("そろえる暗い線が見つかりませんでした。しきい値を上げてみてください")
    out = bytearray(w * h * 4)
    # ななめや塊はそのまま残し、ほぼ水平・垂直だけ直線にする
    h_count = v_count = keep = 0
    for comp in _components(mask, w, h):
        xs = [p % w for p in comp]
        ys = [p // w for p in comp]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        ink = (40, 40, 40, 255)
        if bh <= 1 + 2 * tol and bw >= 4:
            my = sorted(ys)[len(ys) // 2]
            for x in range(x0, x1 + 1):
                i = (my * w + x) * 4
                out[i:i + 4] = bytes(ink)
            h_count += 1
        elif bw <= 1 + 2 * tol and bh >= 4:
            mx = sorted(xs)[len(xs) // 2]
            for y in range(y0, y1 + 1):
                i = (y * w + mx) * 4
                out[i:i + 4] = bytes(ink)
            v_count += 1
        else:
            for p in comp:
                i = p * 4
                out[i:i + 4] = data[i:i + 4]
            keep += 1
    if h_count + v_count == 0:
        raise AxisSnapError("ほぼ水平・垂直の線が見つかりませんでした")
    return bytes(out), h_count, v_count


def describe(h_count: int, v_count: int) -> str:
    return (f"水平 {h_count} 本、垂直 {v_count} 本をそろえました"
            "（間取りの清書にはならない）")
