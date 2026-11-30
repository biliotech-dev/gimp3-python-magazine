# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-40：同じ位置の暗い点を探す（センサーのゴミ取りにはならない。GIMP なしで動く）。

- 大きさが同じ 2〜6 枚で、局所より暗い小さい点が同じ位置に出るところへ印を付ける
- 画素は塗らない。センサーのゴミ取りにはならない。OpenCV は使わない
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_FRAMES = 6
MIN_FRAMES = 2
MAX_BLOB = 8
NOTE = ("結果は目安です。このツールはセンサーのゴミ取りではありません。"
        "同じ位置の暗い点に印を付けただけです。同じ構図の写真だけだと、"
        "景色の暗い点も印になることがあります。最後は、自分の目で確かめてください")


class DustMarkError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise DustMarkError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise DustMarkError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_clean() -> None:
    raise DustMarkError("このツールは、センサーのゴミ取りにはなりません。同じ位置の暗い点に印を付けるだけです")


def naive_one(data: bytes, w: int, h: int, thresh: int = 80) -> bytes:
    """失敗の見本：1 枚だけで、暗い画素を全部印にする。"""
    check_size(w, h)
    out = bytearray(w * h * 4)
    for i in range(w * h):
        r, g, b, a = data[i * 4:i * 4 + 4]
        if a >= 128 and (r * 3 + g * 6 + b) // 10 <= thresh:
            out[i * 4:i * 4 + 4] = bytes((200, 30, 30, 255))
    return bytes(out)


def _luma(data: bytes, i: int) -> int:
    r, g, b, a = data[i * 4:i * 4 + 4]
    if a < 128:
        return 255
    return (r * 3 + g * 6 + b) // 10


def _integral(gray: List[int], w: int, h: int) -> List[int]:
    iw = w + 1
    s = [0] * (iw * (h + 1))
    for y in range(h):
        row = 0
        base = (y + 1) * iw
        prev = y * iw
        for x in range(w):
            row += gray[y * w + x]
            s[base + x + 1] = s[prev + x + 1] + row
    return s


def _box_mean(s: List[int], w: int, h: int, x: int, y: int, rad: int) -> int:
    iw = w + 1
    x0 = max(0, x - rad)
    y0 = max(0, y - rad)
    x1 = min(w, x + rad + 1)
    y1 = min(h, y + rad + 1)
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        return 0
    total = s[y1 * iw + x1] - s[y0 * iw + x1] - s[y1 * iw + x0] + s[y0 * iw + x0]
    return total // area


def _dark_mask(data: bytes, w: int, h: int, delta: int, rad: int) -> bytearray:
    gray = [_luma(data, i) for i in range(w * h)]
    integ = _integral(gray, w, h)
    mask = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            i = y * w + x
            mean = _box_mean(integ, w, h, x, y, rad)
            if gray[i] + delta <= mean and gray[i] <= 180:
                mask[i] = 1
    return mask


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


def _plus(out: bytearray, w: int, h: int, x: int, y: int) -> None:
    """赤い十字（中心と上下左右 2 画素）。"""
    ink = bytes((200, 30, 30, 255))
    for dx, dy in ((0, 0), (1, 0), (-1, 0), (2, 0), (-2, 0), (0, 1), (0, -1), (0, 2), (0, -2)):
        px, py = x + dx, y + dy
        if 0 <= px < w and 0 <= py < h:
            i = (py * w + px) * 4
            out[i:i + 4] = ink


def marks(frames: Sequence[Tuple[bytes, int, int]], delta: int = 30, radius: int = 4) -> Tuple[bytes, int, int, int]:
    """同じ位置の小さい暗い点に印を付けたレイヤーを返す。"""
    n = len(frames)
    if n < MIN_FRAMES or n > MAX_FRAMES:
        raise DustMarkError(f"写真は {MIN_FRAMES}〜{MAX_FRAMES} 枚にしてください")
    if not (5 <= delta <= 80):
        raise DustMarkError("差のしきい値は 5〜80 にしてください")
    if not (2 <= radius <= 12):
        raise DustMarkError("周りを見る範囲は 2〜12 画素にしてください")
    w0 = h0 = None
    masks: List[bytearray] = []
    for data, w, h in frames:
        check_size(w, h)
        if len(data) != w * h * 4:
            raise DustMarkError("画素の数が合いません")
        if w0 is None:
            w0, h0 = w, h
        elif (w, h) != (w0, h0):
            raise DustMarkError("写真の大きさを、すべて同じにしてください")
        masks.append(_dark_mask(data, w, h, delta, radius))
    # すべての枚に出た画素だけ残す
    vote = bytearray(w0 * h0)
    for i in range(w0 * h0):
        if all(m[i] for m in masks):
            vote[i] = 1
    out = bytearray(w0 * h0 * 4)
    count = 0
    for comp in _components(vote, w0, h0):
        if not (1 <= len(comp) <= MAX_BLOB):
            continue
        xs = [p % w0 for p in comp]
        ys = [p // w0 for p in comp]
        if max(xs) - min(xs) + 1 > 5 or max(ys) - min(ys) + 1 > 5:
            continue
        cx = sorted(xs)[len(xs) // 2]
        cy = sorted(ys)[len(ys) // 2]
        _plus(out, w0, h0, cx, cy)
        count += 1
    if count == 0:
        raise DustMarkError("同じ位置の暗い点が見つかりませんでした")
    return bytes(out), w0, h0, count


def describe(count: int, n_frames: int) -> str:
    return f"{n_frames} 枚で、同じ位置の暗い点を {count} 個見つけました（センサーのゴミ取りにはならない）"
