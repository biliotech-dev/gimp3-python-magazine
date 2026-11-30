# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-15：2 枚を指定した距離だけずらし、重なりを混ぜる（自動のつなぎ合わせはしない）。

- 特徴点の照合も、OpenCV の Stitcher も使わない。ずらす距離は使う人が指定する
- モデルをその場で取ることもしない（GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S

MAX_SIDE = S.MAX_SIDE
MAX_PIXELS = S.MAX_PIXELS
MAX_SHIFT = 4000
NOTE = ("結果は目安です。このツールは自動でつなぎ目を探していません。"
        "指定した距離だけずらして、重なったところを混ぜただけです。最後は、自分の目で確かめてください")


class PanoBlendError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    S.check_size(w, h)


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない。"""
    S.refuse_real_model(path)


def refuse_stitcher() -> None:
    """自動でつなぎ目を探すツールは、この回では使わない。"""
    raise PanoBlendError("このツールは、自動でつなぎ目を探したり、OpenCV の合成を使ったりしません。ずらす距離は、自分で指定してください")


def check_shift(dx: int, dy: int) -> Tuple[int, int]:
    if int(dx) == 0 and int(dy) == 0:
        raise PanoBlendError("ずらす距離が 0 です。2 枚が同じ位置に重なります")
    if abs(int(dx)) > MAX_SHIFT or abs(int(dy)) > MAX_SHIFT:
        raise PanoBlendError(f"ずらす距離は {MAX_SHIFT} 画素までです")
    return int(dx), int(dy)


def canvas_box(w1: int, h1: int, w2: int, h2: int, dx: int, dy: int) -> Tuple[int, int, int, int]:
    """戻り値は (原点の x, 原点の y, 幅, 高さ)。原点はキャンバスの左上（負もあり得る）。"""
    check_size(w1, h1)
    check_size(w2, h2)
    x0 = min(0, dx)
    y0 = min(0, dy)
    x1 = max(w1, dx + w2)
    y1 = max(h1, dy + h2)
    cw, ch = x1 - x0, y1 - y0
    if cw * ch > MAX_PIXELS or cw > MAX_SIDE or ch > MAX_SIDE:
        raise PanoBlendError(f"重ねたあとの画像が大きすぎます（{cw}×{ch}）")
    return x0, y0, cw, ch


def naive_stack(a: bytes, w1: int, h1: int, b: bytes, w2: int, h2: int) -> bytes:
    """失敗の見本：ずらさず (0,0) に重ね、上の絵で下を覆う。"""
    check_size(w1, h1)
    check_size(w2, h2)
    if len(a) != w1 * h1 * 4 or len(b) != w2 * h2 * 4:
        raise PanoBlendError("画素の列の長さが、幅と高さに合いません")
    cw, ch = max(w1, w2), max(h1, h2)
    out = bytearray(cw * ch * 4)
    for y in range(h1):
        for x in range(w1):
            out[(y * cw + x) * 4:(y * cw + x) * 4 + 4] = a[(y * w1 + x) * 4:(y * w1 + x) * 4 + 4]
    for y in range(h2):
        for x in range(w2):
            out[(y * cw + x) * 4:(y * cw + x) * 4 + 4] = b[(y * w2 + x) * 4:(y * w2 + x) * 4 + 4]
    return bytes(out)


def _pix(src: bytes, w: int, x: int, y: int) -> bytes:
    i = (y * w + x) * 4
    return src[i:i + 4]


def place_and_blend(a: bytes, w1: int, h1: int, b: bytes, w2: int, h2: int,
                    dx: int, dy: int) -> Tuple[bytes, int, int]:
    """A を (0,0)、B を (dx,dy) に置き、重なりは横方向に線形に混ぜる。"""
    if len(a) != w1 * h1 * 4 or len(b) != w2 * h2 * 4:
        raise PanoBlendError("画素の列の長さが、幅と高さに合いません")
    dx, dy = check_shift(dx, dy)
    ox, oy, cw, ch = canvas_box(w1, h1, w2, h2, dx, dy)
    out = bytearray(cw * ch * 4)
    # 重なりの横の幅（線形の混ぜに使う）
    overlap_left = max(0, dx)
    overlap_right = min(w1, dx + w2)
    span = max(1, overlap_right - overlap_left)

    def in_a(x, y):
        return 0 <= x < w1 and 0 <= y < h1

    def in_b(x, y):
        return dx <= x < dx + w2 and dy <= y < dy + h2

    for y in range(ch):
        for x in range(cw):
            gx, gy = x + ox, y + oy  # 座標は A の (0,0) 基準
            ia, ib = in_a(gx, gy), in_b(gx, gy)
            j = (y * cw + x) * 4
            if ia and not ib:
                out[j:j + 4] = _pix(a, w1, gx, gy)
            elif ib and not ia:
                out[j:j + 4] = _pix(b, w2, gx - dx, gy - dy)
            elif ia and ib:
                pa = _pix(a, w1, gx, gy)
                pb = _pix(b, w2, gx - dx, gy - dy)
                t = (gx - overlap_left) / span  # 0=A, 1=B
                t = min(1.0, max(0.0, t))
                out[j:j + 4] = bytes(int(pa[c] * (1 - t) + pb[c] * t + 0.5) for c in range(4))
    return bytes(out), cw, ch


def describe(dx: int, dy: int, cw: int, ch: int) -> List[str]:
    return [
        f"ずらす距離 {dx},{dy}。重ねた大きさ {cw}×{ch}（自動ではつなぎ目を探さない）",
        NOTE,
    ]


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "MAX_SHIFT", "NOTE", "PanoBlendError",
    "check_size", "refuse_real_model", "refuse_stitcher", "check_shift",
    "canvas_box", "naive_stack", "place_and_blend", "describe",
]
