# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-17：平行移動だけ位置を合わせる（特徴点のモデルは使わない）。"""
from __future__ import annotations

from typing import Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_SEARCH = 20
NOTE = "結果は目安です。このツールは特徴点のモデルを動かしていません。回転や大きさの違いは扱いません。明るさの差の合計がいちばん小さい平行移動だけを探しただけです。最後は、自分の目で確かめてください"


class AlignShiftError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise AlignShiftError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise AlignShiftError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_features() -> None:
    """特徴点で合わせるツールは、この回では使わない。"""
    raise AlignShiftError("このツールは、特徴点のモデルや OpenCV の位置合わせを使いません。平行移動だけを、明るさの差の合計から探します")


def _gray(data: bytes, w: int, h: int) -> list:
    return [(data[i * 4] + data[i * 4 + 1] + data[i * 4 + 2]) // 3 for i in range(w * h)]


def _sad(a: list, b: list, w: int, h: int, dx: int, dy: int) -> int:
    """B を (dx, dy) だけずらして A と比べた、明るさの差の合計。"""
    s = n = 0
    y0, y1 = max(0, dy), min(h, h + dy)
    x0, x1 = max(0, dx), min(w, w + dx)
    for y in range(y0, y1):
        ia = y * w
        ib = (y - dy) * w - dx
        for x in range(x0, x1):
            s += abs(a[ia + x] - b[ib + x])
            n += 1
    return s if n else 10**18


def find_offset(a: bytes, b: bytes, w: int, h: int, limit: int = MAX_SEARCH):
    """B を何画素ずらすと A に重なるか（明るさの差の合計がいちばん小さい平行移動）。"""
    check_size(w, h)
    if len(a) != w * h * 4 or len(b) != w * h * 4:
        raise AlignShiftError("画素の列の長さが、幅と高さに合いません")
    lim = int(limit)
    if lim < 1 or lim > MAX_SEARCH:
        raise AlignShiftError(f"探す範囲は 1〜{MAX_SEARCH} 画素にしてください")
    ga, gb = _gray(a, w, h), _gray(b, w, h)
    best = None
    for dy in range(-lim, lim + 1):
        for dx in range(-lim, lim + 1):
            e = _sad(ga, gb, w, h, dx, dy)
            cand = (e, abs(dx) + abs(dy), dx, dy)
            if best is None or cand < best:
                best = cand
    e, _l, dx, dy = best
    e0 = _sad(ga, gb, w, h, 0, 0)
    edge = max(abs(dx), abs(dy)) == lim
    return dx, dy, e, e0, edge


def check_result(dx: int, dy: int, edge: bool) -> Tuple[int, int]:
    if edge:
        raise AlignShiftError("ずれが探す範囲の端です。もっと大きくずれているかもしれません")
    if dx == 0 and dy == 0:
        raise AlignShiftError("ずらす距離が 0 です。すでに重なっているか、ずれを見つけられませんでした")
    return int(dx), int(dy)


def naive_stack(a: bytes, b: bytes, w: int, h: int) -> bytes:
    """失敗の見本：ずらさず (0,0) に重ね、上の絵で下を覆う。"""
    check_size(w, h)
    return bytes(b)


def place_shifted(a: bytes, b: bytes, w: int, h: int, dx: int, dy: int) -> Tuple[bytes, int, int]:
    """A を基準に置き、B を (dx, dy) だけずらして重ねる（重なりは上の絵）。必要ならキャンバスを広げる。"""
    check_size(w, h)
    dx, dy = int(dx), int(dy)
    if dx == 0 and dy == 0:
        raise AlignShiftError("ずらす距離が 0 です。すでに重なっているか、ずれを見つけられませんでした")
    ox = min(0, dx)
    oy = min(0, dy)
    cw = w + max(0, dx) - ox
    ch = h + max(0, dy) - oy
    check_size(cw, ch)
    out = bytearray(cw * ch * 4)
    def blit(src, sx, sy):
        for y in range(h):
            dy_ = sy + y
            for x in range(w):
                dx_ = sx + x
                i = (dy_ * cw + dx_) * 4
                p = (y * w + x) * 4
                if src[p + 3] >= 128:
                    out[i:i + 4] = src[p:p + 4]
    blit(a, -ox, -oy)
    blit(b, dx - ox, dy - oy)
    return bytes(out), cw, ch


def describe(dx: int, dy: int, edge: bool) -> str:
    extra = "。探す範囲の端です" if edge else ""
    return f"平行移動のずれ {dx},{dy}（特徴点は使わない{extra}）"
