# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-13：合成した物の色を、周りの背景に合わせる（なじませのモデルは使わない）。

- 色の移し替えは、ステップ3-10 と同じ手元の計算（平均とばらつき）を、選択範囲の内側だけに使う
- 参照は、同じ画像の「選択の外側」（周りの背景）
- 影は自動では作らない。なじませのモデルも、その場で取ることもしない
  （GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import colormatch as C
from . import selectai as S

MAX_SIDE = S.MAX_SIDE
MAX_PIXELS = min(S.MAX_PIXELS, C.MAX_PIXELS)
NOTE = ("結果は目安です。このツールはなじませのモデルを動かしていません。"
        "周りの色の平均とばらつきに合わせただけです。影は自動では作っていません。"
        "最後は、自分の目で確かめてください")


class HarmonizeError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    S.check_size(w, h)
    if w * h > MAX_PIXELS:
        raise HarmonizeError(f"画像が大きすぎます（{w}×{h}＝{w * h:,} 画素まで）")


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない。"""
    S.refuse_real_model(path)


def _ensure(data: bytes, w: int, h: int, mask: bytes) -> None:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise HarmonizeError("画素の列の長さが、幅と高さに合いません")
    if len(mask) != w * h:
        raise HarmonizeError("マスクの大きさが、画像に合いません")
    if sum(1 for v in mask if v >= 128) == 0:
        raise HarmonizeError("合わせるところを、先に選択範囲にしてください")
    if sum(1 for v in mask if v < 128) == 0:
        raise HarmonizeError("周りの背景がありません。画像の全部が選択範囲です")


def invert_mask(mask: bytes, cut: int = 128) -> bytes:
    return bytes(0 if v >= cut else 255 for v in mask)


def naive_self_match(data: bytes, w: int, h: int, mask: bytes) -> bytes:
    """失敗の見本：物の色を、物自身に合わせる（見た目はほとんど変わらない）。"""
    _ensure(data, w, h, mask)
    src = C.stats(data, mask)
    coef = C.plan(src, src)
    return apply_masked(data, coef, mask)


def naive_shadow(data: bytes, w: int, h: int, mask: bytes,
                 ox: int = 8, oy: int = 8, gray: int = 40) -> bytes:
    """失敗の見本：選択の右下に、灰色の楕円を足して影だとする。"""
    _ensure(data, w, h, mask)
    xs = [x for y in range(h) for x in range(w) if mask[y * w + x] >= 128]
    ys = [y for y in range(h) for x in range(w) if mask[y * w + x] >= 128]
    if not xs:
        raise HarmonizeError("合わせるところを、先に選択範囲にしてください")
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx = (x0 + x1) / 2 + ox
    cy = (y0 + y1) / 2 + oy
    rx = max(2.0, (x1 - x0 + 1) / 2)
    ry = max(2.0, (y1 - y0 + 1) / 4)
    out = bytearray(data)
    for y in range(h):
        for x in range(w):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                j = (y * w + x) * 4
                # すでに物があるところは塗らない（背景にだけ足す）
                if mask[y * w + x] < 128:
                    out[j:j + 4] = bytes((gray, gray, gray, 255))
    return bytes(out)


def apply_masked(data: bytes, coef, mask: bytes, strength: float = 0.8) -> bytes:
    changed = C.apply(data, coef, strength)
    out = bytearray(data)
    for i, v in enumerate(mask):
        if v >= 128:
            j = i * 4
            out[j:j + 3] = changed[j:j + 3]
    return bytes(out)


def match_surround(data: bytes, w: int, h: int, mask: bytes,
                   strength: float = 0.8) -> bytes:
    """選択の内側だけを、同じ画像の外側（周り）の色に合わせる。"""
    _ensure(data, w, h, mask)
    C.check_strength(strength)
    bg = invert_mask(mask)
    try:
        src = C.stats(data, mask)
        ref = C.stats(data, bg)
    except C.ColorMatchError as e:
        raise HarmonizeError(str(e)) from e
    coef = C.plan(src, ref)
    return apply_masked(data, coef, mask, strength)


def describe(strength: float) -> List[str]:
    return [
        f"周りの色に合わせる（強さ {strength:.2f}。影は自動では作らない）",
        NOTE,
    ]


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "NOTE", "HarmonizeError",
    "check_size", "refuse_real_model", "invert_mask",
    "naive_self_match", "naive_shadow", "apply_masked", "match_surround",
    "describe",
]
