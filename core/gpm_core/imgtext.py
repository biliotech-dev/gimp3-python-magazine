# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-19：画像の文字らしい塊の位置だけを探す（OCR のモデルは使わない。文字は読まない）。"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_BOXES = 40
MIN_AREA = 8
NOTE = "結果は目安です。このツールは OCR のモデルを動かしていません。文字は読んでいません。コントラストの塊の位置を四角で出しただけです。最後は、自分の目で確かめて、文字は自分で入れてください"


class ImgTextError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise ImgTextError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise ImgTextError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_ocr() -> None:
    """文字を読むモデルや、外の OCR は使わない。"""
    raise ImgTextError("このツールは、OCR のモデルも Tesseract も使いません。文字を読んだり、画像を送ったりしません")


def naive_would_send(url: str, queued: List[str]) -> None:
    """失敗の見本：送り先の URL をリストへ足すだけで、実際には送らない。"""
    queued.append(url)


def _ink(data: bytes, w: int, h: int, cut: int = 128) -> bytearray:
    """明るい地に暗い文字を想定し、暗い不透明画素を 1 にする。"""
    mask = bytearray(w * h)
    for i in range(w * h):
        p = i * 4
        if data[p + 3] < 128:
            continue
        y = 0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2]
        if y < cut:
            mask[i] = 1
    return mask


def _components(mask: bytearray, w: int, h: int) -> List[Tuple[int, int, int, int, int]]:
    """4 近傍の連結。返すのは (x, y, bw, bh, 面積)。"""
    seen = bytearray(w * h)
    boxes = []
    for y in range(h):
        for x in range(w):
            i = y * w + x
            if not mask[i] or seen[i]:
                continue
            stack = [i]
            seen[i] = 1
            x0 = x1 = x
            y0 = y1 = y
            area = 0
            while stack:
                j = stack.pop()
                area += 1
                yj, xj = divmod(j, w)
                if xj < x0: x0 = xj
                if xj > x1: x1 = xj
                if yj < y0: y0 = yj
                if yj > y1: y1 = yj
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = xj + dx, yj + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        k = ny * w + nx
                        if mask[k] and not seen[k]:
                            seen[k] = 1
                            stack.append(k)
            if area >= MIN_AREA:
                boxes.append((x0, y0, x1 - x0 + 1, y1 - y0 + 1, area))
    boxes.sort(key=lambda b: (b[1], b[0]))
    if len(boxes) > MAX_BOXES:
        raise ImgTextError(f"文字らしい塊が多すぎます（{MAX_BOXES} 個まで）")
    return boxes


def find_boxes(data: bytes, w: int, h: int, cut: int = 128) -> List[Tuple[int, int, int, int]]:
    """文字らしい暗い塊の外接四角（x, y, 幅, 高さ）。中の文字は読まない。"""
    check_size(w, h)
    if len(data) != w * h * 4:
        raise ImgTextError("画素の列の長さが、幅と高さに合いません")
    boxes = _components(_ink(data, w, h, cut), w, h)
    return [(x, y, bw, bh) for x, y, bw, bh, _a in boxes]


def naive_one_box(data: bytes, w: int, h: int, cut: int = 128) -> List[Tuple[int, int, int, int]]:
    """失敗の見本：暗い画素全体を、1 つの四角にまとめる。"""
    check_size(w, h)
    mask = _ink(data, w, h, cut)
    xs = [i % w for i, v in enumerate(mask) if v]
    ys = [i // w for i, v in enumerate(mask) if v]
    if not xs:
        return []
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return [(x0, y0, x1 - x0 + 1, y1 - y0 + 1)]


def describe(boxes: Sequence[Tuple[int, int, int, int]]) -> str:
    return f"文字らしい塊 {len(boxes)} 個（文字は読んでいない）"
