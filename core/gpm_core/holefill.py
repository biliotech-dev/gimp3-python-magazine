# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-6〜4-9：選択範囲の穴を、周りの画素から塗る（AI のモデルは動かさない）。

- LaMa・Resynthesizer・生成のモデルは、この部品では動かない。モデルをその場で取ることも、
  ネットに画像を送ることもない（GPM_AI_ALLOW_REAL_CALLS を立てても、この回の道は開かない）
- 代わりに、穴の外のいちばん近い画素の色をコピーする見本を出す
- 結果は目安。「合格」とは言わない。元の画素は、この部品では変えない（塗った画素のバイト列を返すだけ）
"""
from __future__ import annotations

from collections import deque
from typing import List, Optional

from . import pngio, selectai as S

MAX_SIDE = S.MAX_SIDE
MAX_PIXELS = S.MAX_PIXELS
MAX_SPOT = 4_000  # ステップ4-9：スポット向けの、塗る画素の上限
NOTE = ("結果は目安です。このツールは AI のモデルを動かしていません。"
        "周りの画素の色をコピーしただけです。最後は、自分の目で確かめてください")


class HoleError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    S.check_size(w, h)


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない。"""
    S.refuse_real_model(path)


def _idx(w: int, x: int, y: int) -> int:
    return y * w + x


def _ensure(data: bytes, mask: bytes, w: int, h: int) -> None:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise HoleError("画素の列の長さが、幅と高さに合いません")
    if len(mask) != w * h:
        raise HoleError("マスクの大きさが、画像に合いません")


def hole_count(mask: bytes, cut: int = 128) -> int:
    return sum(1 for v in mask if v >= cut)


def naive_mean_fill(data: bytes, mask: bytes, w: int, h: int, cut: int = 128) -> bytes:
    """失敗の見本：穴の中の色の平均で、穴を塗りつぶす（消したい物の色が残る）。"""
    _ensure(data, mask, w, h)
    sr = sg = sb = n = 0
    for i, v in enumerate(mask):
        if v >= cut:
            j = i * 4
            sr += data[j]
            sg += data[j + 1]
            sb += data[j + 2]
            n += 1
    if n == 0:
        raise HoleError("塗るところを、先に選択範囲にしてください")
    r, g, b = sr // n, sg // n, sb // n
    out = bytearray(w * h * 4)
    for i, v in enumerate(mask):
        j = i * 4
        if v >= cut:
            out[j:j + 4] = bytes((r, g, b, 255))
    return bytes(out)


def nearest_fill(data: bytes, mask: bytes, w: int, h: int, cut: int = 128) -> bytes:
    """穴の外の、いちばん近い画素の色をコピーする（AI ではない）。穴の外は透明のまま返す。"""
    _ensure(data, mask, w, h)
    n = hole_count(mask, cut)
    if n == 0:
        raise HoleError("塗るところを、先に選択範囲にしてください")
    if n == w * h:
        raise HoleError("画像の全部が選択範囲では、周りから塗れません")
    # 複数の開始点からの幅優先。親の色をコピーする
    out = bytearray(w * h * 4)  # 穴の外は透明
    color = [(0, 0, 0, 0)] * (w * h)
    seen = bytearray(w * h)
    q = deque()
    for y in range(h):
        for x in range(w):
            i = _idx(w, x, y)
            if mask[i] < cut and data[i * 4 + 3]:
                rgba = (data[i * 4], data[i * 4 + 1], data[i * 4 + 2], 255)
                color[i] = rgba
                seen[i] = 1
                q.append((x, y))
    if not q:
        raise HoleError("選択範囲の周りに、コピーできる画素がありません")
    while q:
        x, y = q.popleft()
        src = color[_idx(w, x, y)]
        if src[3] == 0:
            continue
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = _idx(w, nx, ny)
                if not seen[i] and mask[i] >= cut:
                    seen[i] = 1
                    color[i] = src
                    j = i * 4
                    out[j:j + 4] = bytes(src)
                    q.append((nx, ny))
    # 穴なのに塗れなかった（全部透明な周り、など）
    if sum(1 for i, v in enumerate(mask) if v >= cut and out[i * 4 + 3] == 0):
        raise HoleError("選択範囲の周りに、コピーできる画素がありません")
    return bytes(out)


def moved_pixels(data: bytes, mask: bytes, w: int, h: int, dx: int, dy: int, cut: int = 128) -> bytes:
    """選択した画素を (dx, dy) だけずらした、新しいレイヤー用の画素（残りは透明）。"""
    _ensure(data, mask, w, h)
    if hole_count(mask, cut) == 0:
        raise HoleError("動かすところを、先に選択範囲にしてください")
    if dx == 0 and dy == 0:
        raise HoleError("動かす距離が 0 です")
    out = bytearray(w * h * 4)
    placed = 0
    for y in range(h):
        for x in range(w):
            i = _idx(w, x, y)
            if mask[i] >= cut and data[i * 4 + 3]:
                nx, ny = x + int(dx), y + int(dy)
                if 0 <= nx < w and 0 <= ny < h:
                    j = _idx(w, nx, ny) * 4
                    out[j:j + 4] = data[i * 4:i * 4 + 4]
                    placed += 1
    if placed == 0:
        raise HoleError("動かすと、画像の外に出てしまいます")
    return bytes(out)


def grow_mask(mask: bytes, w: int, h: int, radius: int, cut: int = 128) -> bytes:
    """選択範囲を radius 画素だけ広げる（影やふちを一緒に塗るため）。0〜20。"""
    r = int(radius)
    if not 0 <= r <= 20:
        raise HoleError("広げる幅は 0〜20 画素にしてください")
    binm = [255 if v >= cut else 0 for v in mask]
    return bytes(S._erode_dilate(binm, w, h, r, False))


def describe_fill(title: str, filled: bytes, w: int, h: int) -> List[str]:
    n = sum(1 for i in range(0, len(filled), 4) if filled[i + 3])
    return [f"{title}：塗った画素 {n}（{100.0 * n / (w * h):.1f}%）", NOTE]


def rgba_png(data: bytes, w: int, h: int) -> bytes:
    if len(data) != w * h * 4:
        raise HoleError("画素の列の長さが、幅と高さに合いません")
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    return pngio.write(w, h, 4, rows)


def check_spot(mask: bytes, max_pixels: int = MAX_SPOT, cut: int = 128) -> int:
    n = hole_count(mask, cut)
    if n == 0:
        raise HoleError("塗るところを、先に選択範囲にしてください")
    if n > max_pixels:
        raise HoleError(f"スポット向けのツールです。塗る画素は {max_pixels:,} までです。大きい範囲は、「周りから塗る」を使ってください")
    return n


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "MAX_SPOT", "NOTE", "HoleError",
    "check_size", "refuse_real_model", "hole_count",
    "naive_mean_fill", "nearest_fill", "moved_pixels", "grow_mask",
    "describe_fill", "rgba_png", "check_spot",
]
