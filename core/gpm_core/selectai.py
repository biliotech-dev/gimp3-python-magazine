# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-2〜4-5：選択のツールの、GIMP なしで動く部分（AI のモデルは動かさない）。

- 本物の SAM・空の分割・人物の部位のモデルは、この部品では動かない。モデルをその場で取ることも、
  ネットに画像を送ることもない（DESIGN.md 7.1。GPM_AI_ALLOW_REAL_CALLS を立てても、この回の道は開かない）
- 代わりに、手元の計算（色の違い・上からのつながり・トリマップ）で、テストの絵では動く見本を出す
- 結果は目安。「合格」とは言わない。元の画素は、この部品では変えない（マスクのバイト列を返すだけ）
"""
from __future__ import annotations

import os
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import ai_guard, pngio

MAX_SIDE = 4096
MAX_PIXELS = 8_000_000
NOTE = "結果は目安です。このツールは AI のモデルを動かしていません。最後は、自分の目で選択範囲を確かめてください"
PARTS = ("hair", "skin", "clothes")
PART_LABELS = {"hair": "髪", "skin": "肌", "clothes": "服"}


class SelectError(ValueError):
    pass


def check_size(w: int, h: int) -> None:
    if w < 1 or h < 1 or w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise SelectError(f"画像が大きすぎます（{MAX_SIDE}px・{MAX_PIXELS:,} 画素まで）")


def refuse_real_model(path: Optional[str] = None) -> None:
    """モデルのファイルや URL を渡されても、この回では動かさない（ダウンロードもしない）。"""
    if path:
        raise SelectError("このツールは、AI のモデルのファイルを使いません。モデルをその場で取ることも、ネットに画像を送ることもありません")
    if ai_guard.Budget.from_env(os.environ).real_allowed:
        raise SelectError("GPM_AI_ALLOW_REAL_CALLS が立っていても、このツールは AI のモデルを呼びません")


def _idx(w: int, x: int, y: int) -> int:
    return y * w + x


def _dist(a: Sequence[int], b: Sequence[int]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _clip_box(w: int, h: int, box: Sequence[int]) -> Tuple[int, int, int, int]:
    x, y, bw, bh = (int(v) for v in box)
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    bw = max(1, min(bw, w - x))
    bh = max(1, min(bh, h - y))
    return x, y, bw, bh


def rgba_rows(data: bytes, w: int, h: int) -> List[List[Tuple[int, int, int, int]]]:
    if len(data) != w * h * 4:
        raise SelectError("画素の列の長さが、幅と高さに合いません")
    out = []
    i = 0
    for _y in range(h):
        row = []
        for _x in range(w):
            row.append((data[i], data[i + 1], data[i + 2], data[i + 3]))
            i += 4
        out.append(row)
    return out


def mask_bytes(rows: Sequence[Sequence[int]], w: int, h: int) -> bytes:
    return bytes(rows[y][x] for y in range(h) for x in range(w))


def naive_box_mask(w: int, h: int, box: Sequence[int]) -> bytes:
    """失敗の見本：囲んだ四角を、そのまま選択範囲にする（背景も入る）。"""
    x, y, bw, bh = _clip_box(w, h, box)
    m = bytearray(w * h)
    for yy in range(y, y + bh):
        for xx in range(x, x + bw):
            m[_idx(w, xx, yy)] = 255
    return bytes(m)


def naive_click_mask(w: int, h: int, px: int, py: int) -> bytes:
    """失敗の見本：クリックした 1 画素だけを選択する。"""
    m = bytearray(w * h)
    if 0 <= px < w and 0 <= py < h:
        m[_idx(w, px, py)] = 255
    return bytes(m)


def box_object_mask(data: bytes, w: int, h: int, box: Sequence[int], threshold: int = 36) -> bytes:
    """囲みのふちの色からの離れ具合で、中の物を残す（AI ではない）。"""
    check_size(w, h)
    x, y, bw, bh = _clip_box(w, h, box)
    px = rgba_rows(data, w, h)
    edge = []
    for xx in range(x, x + bw):
        edge.append(px[y][xx][:3])
        edge.append(px[y + bh - 1][xx][:3])
    for yy in range(y, y + bh):
        edge.append(px[yy][x][:3])
        edge.append(px[yy][x + bw - 1][:3])
    bg = tuple(sorted(c[i] for c in edge)[len(edge) // 2] for i in range(3))
    lo, hi = threshold, threshold * 3
    m = bytearray(w * h)
    for yy in range(y, y + bh):
        for xx in range(x, x + bw):
            d = _dist(px[yy][xx][:3], bg)
            if d <= lo:
                v = 0
            elif d >= hi:
                v = 255
            else:
                v = round((d - lo) * 255 / (hi - lo))
            m[_idx(w, xx, yy)] = v * px[yy][xx][3] // 255
    return bytes(m)


def click_object_mask(data: bytes, w: int, h: int, px0: int, py0: int, threshold: int = 36) -> bytes:
    """クリックした画素に近い色を、つながっている範囲だけ残す（AI ではない）。"""
    check_size(w, h)
    if not (0 <= px0 < w and 0 <= py0 < h):
        raise SelectError("クリックの位置が、画像の外です")
    px = rgba_rows(data, w, h)
    seed = px[py0][px0]
    if seed[3] == 0:
        raise SelectError("クリックした場所は、透明です")
    m = bytearray(w * h)
    seen = bytearray(w * h)
    q = deque([(px0, py0)])
    seen[_idx(w, px0, py0)] = 1
    while q:
        x, y = q.popleft()
        if _dist(px[y][x][:3], seed[:3]) > threshold * 2 or px[y][x][3] == 0:
            continue
        m[_idx(w, x, y)] = 255
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[_idx(w, nx, ny)]:
                seen[_idx(w, nx, ny)] = 1
                q.append((nx, ny))
    return bytes(m)


def _sky_like(rgb: Sequence[int]) -> bool:
    r, g, b = rgb
    bright = (r + g + b) / 3
    return bright >= 140 and b >= r - 8 and b >= g - 16


def naive_sky_mask(data: bytes, w: int, h: int) -> bytes:
    """失敗の見本：空らしい色の画素を、位置に関係なく全部残す（服の青も入る）。"""
    px = rgba_rows(data, w, h)
    m = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            if _sky_like(px[y][x][:3]) and px[y][x][3]:
                m[_idx(w, x, y)] = 255
    return bytes(m)


def sky_mask(data: bytes, w: int, h: int) -> bytes:
    """上の辺からつながっている、空らしい色だけを残す（AI ではない）。"""
    check_size(w, h)
    px = rgba_rows(data, w, h)
    m = bytearray(w * h)
    seen = bytearray(w * h)
    q = deque()
    for x in range(w):
        if _sky_like(px[0][x][:3]):
            q.append((x, 0))
            seen[x] = 1
    while q:
        x, y = q.popleft()
        if not _sky_like(px[y][x][:3]) or px[y][x][3] == 0:
            continue
        m[_idx(w, x, y)] = 255
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not seen[_idx(w, nx, ny)]:
                seen[_idx(w, nx, ny)] = 1
                q.append((nx, ny))
    return bytes(m)


def naive_feather(mask: bytes, w: int, h: int, radius: int = 6) -> bytes:
    """失敗の見本：選択の輪郭を、同じ強さでぼかす（細い毛先も同じ幅で薄くなる）。"""
    r = max(1, int(radius))
    src = list(mask)
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            s = n = 0
            for yy in range(max(0, y - r), min(h, y + r + 1)):
                for xx in range(max(0, x - r), min(w, x + r + 1)):
                    s += src[_idx(w, xx, yy)]
                    n += 1
            out[_idx(w, x, y)] = s // n
    return bytes(out)

def _binarize(mask: bytes, cut: int = 128) -> List[int]:
    return [255 if v >= cut else 0 for v in mask]


def _erode_dilate(mask: Sequence[int], w: int, h: int, rad: int, erode: bool) -> List[int]:
    r = max(0, int(rad))
    if r == 0:
        return list(mask)
    tmp = [0] * (w * h)
    out = [0] * (w * h)
    pick = min if erode else max
    for y in range(h):
        for x in range(w):
            v = 255 if erode else 0
            for xx in range(max(0, x - r), min(w, x + r + 1)):
                v = pick(v, mask[_idx(w, xx, y)])
            tmp[_idx(w, x, y)] = v
    for y in range(h):
        for x in range(w):
            v = 255 if erode else 0
            for yy in range(max(0, y - r), min(h, y + r + 1)):
                v = pick(v, tmp[_idx(w, x, yy)])
            out[_idx(w, x, y)] = v
    return out


def refine_matte(data: bytes, mask: bytes, w: int, h: int, inner: int = 2, outer: int = 8) -> bytes:
    """選択を核にトリマップを作り、未知の画素は「確かな前景／背景」への色の近さで透明度を決める。"""
    check_size(w, h)
    if len(mask) != w * h:
        raise SelectError("マスクの大きさが、画像に合いません")
    px = rgba_rows(data, w, h)
    binm = _binarize(mask)
    core = _erode_dilate(binm, w, h, inner, True)
    wide = _erode_dilate(binm, w, h, outer, False)
    fg = bg = (0, 0, 0)
    nf = nb = 0
    for y in range(h):
        for x in range(w):
            i = _idx(w, x, y)
            if core[i]:
                r, g, b, a = px[y][x]
                fg = (fg[0] + r, fg[1] + g, fg[2] + b)
                nf += 1
            elif not wide[i]:
                r, g, b, a = px[y][x]
                bg = (bg[0] + r, bg[1] + g, bg[2] + b)
                nb += 1
    if nf:
        fg = tuple(v // nf for v in fg)
    if nb:
        bg = tuple(v // nb for v in bg)
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            i = _idx(w, x, y)
            if core[i]:
                out[i] = 255
            elif not wide[i]:
                out[i] = 0
            else:
                d0 = _dist(px[y][x][:3], bg) if nb else 0
                d1 = _dist(px[y][x][:3], fg) if nf else 1
                out[i] = 0 if d0 + d1 == 0 else round(255 * d0 / (d0 + d1))
    return bytes(out)


def _part_of(rgb: Sequence[int]) -> Optional[str]:
    r, g, b = rgb
    if b >= r + 20 and b >= g + 10:
        return "clothes"
    if r >= 150 and 70 <= g <= 200 and b >= 70 and r > b + 20 and r > g and (g - b) >= 10:
        return "skin"
    if r >= 60 and r > g >= b and r - b >= 25 and g < 160:
        return "hair"
    return None


def naive_person_mask(data: bytes, w: int, h: int) -> bytes:
    """失敗の見本：背景以外を、全部「人物」1 枚のマスクにする（部位が分からない）。"""
    px = rgba_rows(data, w, h)
    m = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            if _part_of(px[y][x][:3]) is not None:
                m[_idx(w, x, y)] = 255
    return bytes(m)


def parts_masks(data: bytes, w: int, h: int) -> Dict[str, bytes]:
    """髪・肌・服を、色の目安で分ける（AI ではない。テストの絵向けの見本）。"""
    check_size(w, h)
    px = rgba_rows(data, w, h)
    out = {k: bytearray(w * h) for k in PARTS}
    for y in range(h):
        for x in range(w):
            p = _part_of(px[y][x][:3])
            if p and px[y][x][3]:
                out[p][_idx(w, x, y)] = 255
    return {k: bytes(v) for k, v in out.items()}



def mask_png(mask: bytes, w: int, h: int) -> bytes:
    """マスクを「白で、α がマスク」の PNG にする（メタデータは入れない）。"""
    if len(mask) != w * h:
        raise SelectError("マスクの大きさが、画像に合いません")
    rows = [bytes(v for m in mask[y * w:(y + 1) * w] for v in (255, 255, 255, m)) for y in range(h)]
    return pngio.write(w, h, 4, rows)


def check_local_file(path, label: str = "画像") -> Path:
    """置き換え用の手元のファイルを確かめる。リンクと、ネットの場所は断る。"""
    if path is None or str(path).strip() == "":
        raise SelectError(f"置き換える{label}を選んでください")
    text = str(path)
    if text.lower().startswith(("http://", "https://", "ftp://")):
        raise SelectError("このツールは、ネットの場所からは画像を取りません。手元のファイルを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise SelectError(f"置き換える{label}は、リンクではない、ふつうのファイルを選んでください")
    return p


def counts(mask: bytes, w: int, h: int, cut: int = 128) -> Tuple[int, Optional[Tuple[int, int, int, int]]]:
    n = x0 = y0 = 0
    x1 = y1 = -1
    x0 = w
    y0 = h
    for y in range(h):
        for x in range(w):
            if mask[_idx(w, x, y)] >= cut:
                n += 1
                if x < x0: x0 = x
                if y < y0: y0 = y
                if x > x1: x1 = x
                if y > y1: y1 = y
    if n == 0:
        return 0, None
    return n, (x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def describe_mask(title: str, mask: bytes, w: int, h: int) -> List[str]:
    n, box = counts(mask, w, h)
    line = f"{title}：残る画素 {n}（{100.0 * n / (w * h):.1f}%）"
    if box:
        line += f"・範囲 {box[0]},{box[1]}（{box[2]}×{box[3]}）"
    return [line, NOTE]


__all__ = [
    "MAX_SIDE", "MAX_PIXELS", "NOTE", "PARTS", "PART_LABELS", "SelectError",
    "check_size", "refuse_real_model", "rgba_rows", "mask_bytes",
    "naive_box_mask", "naive_click_mask", "box_object_mask", "click_object_mask",
    "naive_sky_mask", "sky_mask", "naive_feather", "refine_matte",
    "naive_person_mask", "parts_masks", "counts", "describe_mask", "mask_png", "check_local_file",
]
