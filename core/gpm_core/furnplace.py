# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-36：手元の家具の絵を床の上に置く（部屋に自動で置くモデルは使わない。GIMP なしで動く）。

- 家具の不透明な部分の下端を、指定した床の高さに合わせ、指定した左位置に置く
- 任意で、足元に単純な楕円の影を足す。部屋や床は自動では探さない
"""
from __future__ import annotations

from typing import Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MIN_SIDE = 16
MAX_SIDE = 200
NOTE = ("結果は目安です。このツールは部屋に自動で置くモデルを動かしていません。"
        "床の位置は、使う人が指定しています。影は単純な楕円です。"
        "最後は、自分の目で確かめてください")


class FurnPlaceError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise FurnPlaceError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise FurnPlaceError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def check_max_side(s: int) -> int:
    s = int(s)
    if s < MIN_SIDE or s > MAX_SIDE:
        raise FurnPlaceError(f"置く大きさは {MIN_SIDE}〜{MAX_SIDE} 画素にしてください")
    return s


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_stage() -> None:
    raise FurnPlaceError("このツールは、部屋に自動で置くモデルではありません。床の位置は、使う人が指定します")


def naive_corner(data: bytes, w: int, h: int, cw: int, ch: int) -> bytes:
    """失敗の見本：床の位置を使わず、左上にそのまま置く。"""
    check_size(w, h)
    check_size(cw, ch)
    out = bytearray(cw * ch * 4)
    mw, mh = min(w, cw), min(h, ch)
    for y in range(mh):
        src = y * w * 4
        dst = y * cw * 4
        out[dst:dst + mw * 4] = data[src:src + mw * 4]
    return bytes(out)


def opaque_bbox(data: bytes, w: int, h: int, amin: int = 8) -> Tuple[int, int, int, int]:
    check_size(w, h)
    if len(data) != w * h * 4:
        raise FurnPlaceError("画素の数が合いません")
    x0, y0, x1, y1 = w, h, -1, -1
    for y in range(h):
        row = y * w
        for x in range(w):
            if data[(row + x) * 4 + 3] >= amin:
                if x < x0:
                    x0 = x
                if y < y0:
                    y0 = y
                if x > x1:
                    x1 = x
                if y > y1:
                    y1 = y
    if x1 < 0:
        raise FurnPlaceError("不透明な家具の絵がありません")
    return x0, y0, x1, y1


def scale_to(data: bytes, w: int, h: int, max_side: int) -> Tuple[bytes, int, int]:
    check_size(w, h)
    max_side = check_max_side(max_side)
    if len(data) != w * h * 4:
        raise FurnPlaceError("画素の数が合いません")
    side = max(w, h)
    if side <= max_side:
        return data, w, h
    nw = max(1, (w * max_side) // side)
    nh = max(1, (h * max_side) // side)
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = y * h // nh
        for x in range(nw):
            sx = x * w // nw
            i = (y * nw + x) * 4
            j = (sy * w + sx) * 4
            out[i:i + 4] = data[j:j + 4]
    return bytes(out), nw, nh


def _blit(out: bytearray, cw: int, ch: int, data: bytes, w: int, h: int, ox: int, oy: int) -> int:
    """src を (ox, oy) に、アルファが 0 でない画素だけ置く。置いた画素数を返す。"""
    n = 0
    for y in range(h):
        dy = oy + y
        if dy < 0 or dy >= ch:
            continue
        for x in range(w):
            dx = ox + x
            if dx < 0 or dx >= cw:
                continue
            j = (y * w + x) * 4
            a = data[j + 3]
            if a == 0:
                continue
            i = (dy * cw + dx) * 4
            if a == 255 or out[i + 3] == 0:
                out[i:i + 4] = data[j:j + 4]
            else:
                # 手前（家具）を優先して上書き。影の上に家具を乗せるとき用
                sa = a
                da = out[i + 3]
                inv = 255 - sa
                out[i] = (data[j] * sa + out[i] * inv) // 255
                out[i + 1] = (data[j + 1] * sa + out[i + 1] * inv) // 255
                out[i + 2] = (data[j + 2] * sa + out[i + 2] * inv) // 255
                out[i + 3] = sa + da * inv // 255
            n += 1
    return n


def _shadow(out: bytearray, cw: int, ch: int, x0: int, y0: int, x1: int, y1: int) -> None:
    """足元の下に、単純な横長の楕円の影を足す。"""
    cx = (x0 + x1) / 2.0
    cy = y1 + 1.0
    rx = max(2.0, (x1 - x0 + 1) / 2.0)
    ry = 3.0
    ix0 = max(0, int(cx - rx) - 1)
    ix1 = min(cw - 1, int(cx + rx) + 1)
    iy0 = max(0, int(cy - ry) - 1)
    iy1 = min(ch - 1, int(cy + ry) + 1)
    for y in range(iy0, iy1 + 1):
        for x in range(ix0, ix1 + 1):
            nx = (x - cx) / rx
            ny = (y - cy) / ry
            d2 = nx * nx + ny * ny
            if d2 >= 1.0:
                continue
            a = int(90 * (1.0 - d2))
            if a <= 0:
                continue
            i = (y * cw + x) * 4
            # 影はすでに塗った画素の下に足す（家具より先に呼ぶ）
            out[i] = 0
            out[i + 1] = 0
            out[i + 2] = 0
            out[i + 3] = max(out[i + 3], a)


def place(data: bytes, w: int, h: int, cw: int, ch: int,
          x: int, floor_y: int, max_side: int = 80, shadow: bool = True) -> Tuple[bytes, int, int, int]:
    """家具を縮小し、不透明な下端を floor_y、左を x に置いたキャンバスを返す。

    floor_y が 0 のときは、キャンバスの一番下（ch-1）を使う。
    戻り値は (画素, 置いた左, 置いた上, 不透明な下端の y)。
    """
    check_size(cw, ch)
    data, w, h = scale_to(data, w, h, max_side)
    x0, y0, x1, y1 = opaque_bbox(data, w, h)
    x = int(x)
    floor_y = int(floor_y)
    if floor_y == 0:
        floor_y = ch - 1
    if not (0 <= x < cw):
        raise FurnPlaceError("置く左の位置が、キャンバスの外です")
    if not (0 <= floor_y < ch):
        raise FurnPlaceError("床の高さが、キャンバスの外です")
    ox = x - x0
    oy = floor_y - y1
    out = bytearray(cw * ch * 4)
    if shadow:
        _shadow(out, cw, ch, ox + x0, oy + y0, ox + x1, oy + y1)
    n = _blit(out, cw, ch, data, w, h, ox, oy)
    if n == 0:
        raise FurnPlaceError("置いた家具が、キャンバスの中に入っていません")
    return bytes(out), ox, oy, floor_y


def describe(x: int, floor_y: int, shadow: bool) -> str:
    sh = "、影あり" if shadow else "、影なし"
    return f"左 {x}、床の高さ {floor_y}{sh} に置きました（部屋に自動では置いていない）"
