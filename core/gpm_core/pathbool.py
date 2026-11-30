# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-20：パスを重ねて合体・型抜きする（外の演算ライブラリは使わない）。

結果は画素のマスクから起こした多角形の目安。完全なベクター演算ではない。
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_POINTS = 400
OPS = ("union", "subtract", "intersect")
NOTE = "結果は目安です。このツールは外の演算ライブラリを使っていません。パスを画素のマスクに塗って演算し、ふちを多角形に戻しただけです。完全なベクター演算ではありません。最後は、自分の目で確かめてください"

Point = Tuple[float, float]
Poly = List[Point]


class PathBoolError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise PathBoolError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise PathBoolError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def check_poly(poly: Sequence[Point], label: str = "パス") -> Poly:
    pts = [(float(x), float(y)) for x, y in poly]
    if len(pts) < 3:
        raise PathBoolError(f"{label}の点が足りません（3 点以上）")
    if len(pts) > MAX_POINTS:
        raise PathBoolError(f"{label}の点が多すぎます（{MAX_POINTS} まで）")
    return pts


def refuse_lib() -> None:
    raise PathBoolError("このツールは、shapely や pyclipper などの外の演算ライブラリを使いません")


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def _inside_edge(y: int, a: Point, b: Point) -> Optional[float]:
    y0, y1 = a[1], b[1]
    if y0 == y1:
        return None
    if min(y0, y1) <= y + 0.5 < max(y0, y1):
        t = (y + 0.5 - y0) / (y1 - y0)
        return a[0] + t * (b[0] - a[0])
    return None


def fill_mask(poly: Sequence[Point], w: int, h: int) -> bytearray:
    """偶数奇数規則で、多角形の内側を 1 にする。"""
    check_size(w, h)
    pts = check_poly(poly)
    mask = bytearray(w * h)
    n = len(pts)
    for y in range(h):
        xs = []
        for i in range(n):
            x = _inside_edge(y, pts[i], pts[(i + 1) % n])
            if x is not None:
                xs.append(x)
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            x0 = max(0, int(round(xs[i])))
            x1 = min(w, int(round(xs[i + 1])))
            for x in range(x0, x1):
                mask[y * w + x] = 1
    return mask


def combine(a: bytearray, b: bytearray, op: str) -> bytearray:
    if op not in OPS:
        raise PathBoolError("演算は、合体・型抜き・重なりのどれかにしてください")
    if len(a) != len(b):
        raise PathBoolError("マスクの大きさが合いません")
    out = bytearray(len(a))
    if op == "union":
        for i, (x, y) in enumerate(zip(a, b)):
            out[i] = 1 if x or y else 0
    elif op == "subtract":
        for i, (x, y) in enumerate(zip(a, b)):
            out[i] = 1 if x and not y else 0
    else:
        for i, (x, y) in enumerate(zip(a, b)):
            out[i] = 1 if x and y else 0
    if not any(out):
        raise PathBoolError("演算の結果が空です")
    return out


def _trace(mask: bytearray, w: int, h: int) -> Poly:
    """外側のふちを、左上から時計回りにたどる（4 近傍）。"""
    start = None
    for y in range(h):
        for x in range(w):
            if mask[y * w + x]:
                start = (x, y)
                break
        if start:
            break
    if start is None:
        raise PathBoolError("演算の結果が空です")
    # 右=0, 下=1, 左=2, 上=3。左手（内側を左に見る）で輪郭
    dirs = ((1, 0), (0, 1), (-1, 0), (0, -1))
    x, y = start
    d = 0
    pts: List[Point] = []
    seen = set()
    for _ in range(w * h * 4):
        if (x, y, d) in seen:
            break
        seen.add((x, y, d))
        # 左へ曲がれるなら曲がる
        for turn in (-1, 0, 1, 2):
            nd = (d + turn) % 4
            dx, dy = dirs[nd]
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and mask[ny * w + nx]:
                pts.append((float(x), float(y)))
                x, y, d = nx, ny, nd
                break
        else:
            break
        if (x, y) == start and len(pts) > 3:
            break
    # 連続する同じ方向の点を間引く
    slim: Poly = []
    for p in pts:
        if len(slim) >= 2:
            ax, ay = slim[-2]
            bx, by = slim[-1]
            cx, cy = p
            if (bx - ax) * (cy - by) == (by - ay) * (cx - bx):
                slim[-1] = p
                continue
        slim.append(p)
    if len(slim) < 3:
        raise PathBoolError("ふちを多角形に戻せませんでした")
    if len(slim) > MAX_POINTS:
        raise PathBoolError(f"ふちの点が多すぎます（{MAX_POINTS} まで）")
    return slim


def operate(a: Sequence[Point], b: Sequence[Point], op: str, w: int, h: int) -> Tuple[Poly, bytearray]:
    check_size(w, h)
    ma, mb = fill_mask(a, w, h), fill_mask(b, w, h)
    out = combine(ma, mb, op)
    return _trace(out, w, h), out


def naive_overlay(a: Sequence[Point], b: Sequence[Point]) -> Tuple[Poly, Poly]:
    """失敗の見本：演算せず、2 つの多角形をそのまま返す。"""
    return check_poly(a, "一方のパス"), check_poly(b, "もう一方のパス")


def describe(op: str, n: int) -> str:
    names = {"union": "合体", "subtract": "型抜き", "intersect": "重なり"}
    return f"{names.get(op, op)}の結果：{n} 点（外の演算ライブラリは使わない）"
