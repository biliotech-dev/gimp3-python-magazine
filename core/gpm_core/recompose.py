# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-34：比率を変える（大事なところを残して切りぬく枠を決める。GIMP なしで動く部分）。

決まり
- 比率ごとに、元の画像に入るいちばん大きい枠を、目立つところ（明るさの変わり目）がいちばん多く入る位置に置く
- 目立つところは、縮めてぼかした明るさの坂で見る（細かい模様やノイズを、目立つところとまちがえないため）
- 選択範囲があれば、それを必ず枠に入れる。入らなければ断る
- 足りない部分を AI で描き足すことはしない（切りぬくか、まわりの色で広げるだけ）
"""
from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

MAX_RATIOS = 6
MAX_TERM = 32
ANALYSIS_SIDE = 400


class RecomposeError(ValueError):
    pass


def parse_ratios(text: str) -> List[Tuple[int, int]]:
    """「1:1, 9:16」→ [(1, 1), (9, 16)]。同じ比率は 1 つにする。"""
    out = []
    for part in re.split(r"[,、\s]+", (text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2})[:：x×](\d{1,2})", part)
        if not m:
            raise RecomposeError(f"比率「{part[:12]}」の形がちがいます。「9:16」のように書いてください")
        a, b = int(m.group(1)), int(m.group(2))
        if not (1 <= a <= MAX_TERM and 1 <= b <= MAX_TERM):
            raise RecomposeError(f"比率の数は 1〜{MAX_TERM} です（{a}:{b}）")
        if all(a * d != b * c for c, d in out):
            out.append((a, b))
    if not out:
        raise RecomposeError("比率を 1 つ以上入れてください（例：1:1, 4:5, 9:16）")
    if len(out) > MAX_RATIOS:
        raise RecomposeError(f"比率は {MAX_RATIOS} 個までです")
    return out


def crop_size(w: int, h: int, a: int, b: int) -> Tuple[int, int]:
    """w×h に入る、a:b のいちばん大きい枠。"""
    if w * b >= h * a:
        return max(1, h * a // b), h
    return w, max(1, w * b // a)


def pad_size(w: int, h: int, a: int, b: int) -> Tuple[int, int]:
    """w×h が入る、a:b のいちばん小さいキャンバス。"""
    if w * b >= h * a:
        return w, -(-w * b // a)
    return -(-h * a // b), h


def analysis_scale(w: int, h: int, side: int = ANALYSIS_SIDE) -> int:
    return max(1, -(-max(w, h) // side))


def energy(gray: Sequence[float], w: int, h: int) -> List[float]:
    """明るさの坂の大きさ（よことたての差の絶対値の和）。"""
    if len(gray) != w * h:
        raise RecomposeError("画素の数が、幅×高さとちがいます")
    e = [0.0] * (w * h)
    for y in range(h):
        for x in range(w):
            i = y * w + x
            e[i] = abs(gray[y * w + min(x + 1, w - 1)] - gray[i]) + abs(gray[min(y + 1, h - 1) * w + x] - gray[i])
    return e


def best_window(e: Sequence[float], w: int, h: int, cw: int, ch: int,
                must: Optional[Tuple[int, int, int, int]] = None) -> Tuple[int, int]:
    """cw×ch の枠の左上。目立つところの合計がいちばん大きい位置（同じなら真ん中に近い位置）。
    must=(x0, y0, x1, y1) があれば、それを必ずふくむ位置だけを見る。"""
    if not (0 < cw <= w and 0 < ch <= h):
        raise RecomposeError("枠が画像より大きいです")
    cols = [sum(e[y * w + x] for y in range(h)) for x in range(w)]
    rows = [sum(e[y * w:(y + 1) * w]) for y in range(h)]
    best = None
    if cw < w:
        line, size, n = cols, cw, w
    else:
        line, size, n = rows, ch, h
    lo, hi = 0, n - size
    if must is not None:
        a0, a1 = (must[0], must[2]) if cw < w else (must[1], must[3])
        if a1 - a0 > size:
            raise RecomposeError("選択範囲が、この比率の枠に入りません")
        lo, hi = max(lo, a1 - size), min(hi, a0)
    center = (n - size) / 2
    s = sum(line[lo:lo + size])
    for p in range(lo, hi + 1):
        if p > lo:
            s += line[p + size - 1] - line[p - 1]
        key = (s, -abs(p - center))
        if best is None or key > best[0]:
            best = (key, p)
    p = best[1]
    return (p, 0) if cw < w else (0, p)


def window_sum(e: Sequence[float], w: int, h: int, cw: int, ch: int, x: int, y: int) -> float:
    """cw×ch の枠（左上 x, y）に入る目立つところの合計。"""
    return sum(e[yy * w + xx] for yy in range(y, y + ch) for xx in range(x, x + cw))


def to_full(p: int, na: int, sa: int, n: int, size: int, center_tie: bool) -> int:
    """縮めた位置 p（長さ na の中の幅 sa の枠）を、元の大きさ（長さ n の中の幅 size）の位置にする。
    真ん中も同じくらい目立つ（center_tie）ときは、元の大きさで真ん中に置く（縮めたときの丸めでずれない）。"""
    if n <= size:
        return 0
    if center_tie or na <= sa:
        return (n - size) // 2
    return min(n - size, max(0, round(p * (n - size) / (na - sa))))
