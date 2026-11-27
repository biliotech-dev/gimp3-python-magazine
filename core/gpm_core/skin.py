# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""肌をなめらかに（core.skin）。ステップ3-8 ニューラルフィルター。

- AI ではない手元の計算（周波数分離）。画像を「大きなむら（低い周波数）」と「細かい模様（高い周波数）」に分け、
  大きなむらだけをならして、細かい模様（毛穴やきめ）は戻す
- ならすのは「肌の色」と「選択範囲」の両方に入るところだけ。目・眉・髪・背景の壁は守る
- 分けた模様は、整数のまま持つ（8 ビットに押しこめない）。戻したとき元と 1 つも違わない
- この部品はネットにつながない。外部ライブラリも使わない
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from .focus import box_mean

MAX_PIXELS = 1_000_000          # 1 回に計算する範囲（選択範囲を囲む四角）の上限。標準の Python で 10 秒ほど（Linux の測定で 100 万画素がおよそ 8 秒）
DETAIL_RADIUS = (1, 20)         # 細かい模様とむらの境目（px）
SMOOTH_RADIUS = (2, 60)         # むらをならす広さ（px）


class SkinError(ValueError):
    pass


def check(w: int, h: int, detail: int, smooth: int, strength: float) -> None:
    if w * h > MAX_PIXELS:
        raise SkinError(f"範囲が大きすぎます（{w}×{h}＝{w * h:,} 画素、上限 {MAX_PIXELS:,}）。顔のまわりだけを選んでください")
    for name, v, (lo, hi) in (("細かさ", detail, DETAIL_RADIUS), ("ならす広さ", smooth, SMOOTH_RADIUS)):
        if type(v) is not int or not lo <= v <= hi:
            raise SkinError(f"{name}は {lo}〜{hi} の整数にしてください")
    if smooth <= detail:
        raise SkinError("ならす広さは、細かさより大きくしてください")
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not 0 <= strength <= 1:
        raise SkinError("強さは 0〜1 にしてください")


def is_skin(r: int, g: int, b: int) -> bool:
    """YCbCr の Cb 77〜127・Cr 133〜173 を肌の色とみなす（Chai・Ngan 1999）。暗すぎるところは除く。"""
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return y > 40 and 77 <= cb <= 127 and 133 <= cr <= 173


def channels(px: bytes, w: int, h: int) -> List[List[int]]:
    """RGBA の並びを、R・G・B の 3 つの列に分ける。"""
    return [list(px[c::4]) for c in range(3)]


def skin_mask(px: bytes, w: int, h: int, selection: Optional[bytes] = None, use_color: bool = True,
              soft: int = 2) -> List[int]:
    """ならすところ（0〜255）。肌の色（use_color）と選択範囲の両方に入るところ。縁は soft px でぼかす。"""
    n = w * h
    base = [255.0 if not use_color or is_skin(px[i * 4], px[i * 4 + 1], px[i * 4 + 2]) else 0.0 for i in range(n)]
    if soft > 0:      # 縁は内側にだけぼかす（肌でないところは 0 のまま）
        base = [v if base[i] else 0.0 for i, v in enumerate(box_mean(base, w, h, soft))]
    sel = selection if selection is not None else bytes([255]) * n
    return [int(round(base[i] * sel[i] / 255)) for i in range(n)]


def separate(c: Sequence[int], w: int, h: int, detail: int) -> Tuple[List[float], List[float]]:
    """（むら, 細かい模様）。模様は元 − むらで、負の数も持つ。むら＋模様で元に戻る。"""
    low = box_mean(c, w, h, detail)
    return low, [c[i] - low[i] for i in range(len(c))]


def separate_8bit(c: Sequence[int], w: int, h: int, detail: int) -> Tuple[List[int], List[int]]:
    """失敗の見本：模様を 128 を真ん中にした 0〜255 に押しこめる（GIMP のレイヤーに置くのと同じ）。"""
    low = [int(round(v)) for v in box_mean(c, w, h, detail)]
    return low, [min(255, max(0, c[i] - low[i] + 128)) for i in range(len(c))]


def join_8bit(low: Sequence[int], high: Sequence[int]) -> List[int]:
    return [min(255, max(0, low[i] + high[i] - 128)) for i in range(len(low))]


def masked_mean(v: Sequence[float], weight: Sequence[float], w: int, h: int, r: int) -> List[float]:
    """肌のところだけの平均（2 回）。目や髪や背景の色を、肌にまぜない。"""
    for _ in range(2):
        num = box_mean([v[i] * weight[i] for i in range(w * h)], w, h, r)
        den = box_mean(weight, w, h, r)
        v = [num[i] / den[i] if den[i] > 1e-6 else v[i] for i in range(w * h)]
    return v


def smooth(px: bytes, w: int, h: int, mask: Sequence[int], detail: int = 3, smooth_r: int = 10,
           strength: float = 0.7) -> bytes:
    """むらだけをならして、細かい模様を戻す。mask が 0 のところは元のまま（1 つも違わない）。"""
    check(w, h, detail, smooth_r, strength)
    out = bytearray(px)
    weight = [m / 255 for m in mask]
    for ci, c in enumerate(channels(px, w, h)):
        low, high = separate(c, w, h, detail)
        flat = masked_mean(low, weight, w, h, smooth_r)
        for i in range(w * h):
            m = mask[i]
            if m:
                k = strength * m / 255
                v = low[i] + (flat[i] - low[i]) * k + high[i]
                out[i * 4 + ci] = 0 if v < 0 else 255 if v > 255 else int(v + 0.5)
    return bytes(out)


def blur_all(px: bytes, w: int, h: int, mask: Sequence[int], r: int = 10) -> bytes:
    """失敗の見本：模様ごと全部をぼかす（「ぼかし」をかけるのと同じ）。"""
    out = bytearray(px)
    for ci, c in enumerate(channels(px, w, h)):
        b = box_mean(box_mean(c, w, h, r), w, h, r)
        for i in range(w * h):
            if mask[i]:
                k = mask[i] / 255
                out[i * 4 + ci] = int(c[i] + (b[i] - c[i]) * k + 0.5)
    return bytes(out)


def measure(px: bytes, w: int, h: int, region: Sequence[bool]) -> Dict[str, float]:
    """region の中の「きめ」（となりとの細かい差の平均）と「むら」（ならした明るさのばらつき）。"""
    y = [int(0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2]) for i in range(w * h)]
    fine = box_mean(y, w, h, 1)
    big = box_mean(y, w, h, 6)
    idx = [i for i in range(w * h) if region[i]]
    if not idx:
        return {"texture": 0.0, "blotch": 0.0}
    tex = sum(abs(y[i] - fine[i]) for i in idx) / len(idx)
    mean = sum(big[i] for i in idx) / len(idx)
    blot = (sum((big[i] - mean) ** 2 for i in idx) / len(idx)) ** 0.5
    return {"texture": round(tex, 2), "blotch": round(blot, 2)}


def count_diff(a: Sequence[int], b: Sequence[int]) -> Tuple[int, int]:
    """（違う数, いちばん大きい違い）。"""
    d = [abs(x - y) for x, y in zip(a, b) if x != y]
    return len(d), max(d, default=0)
