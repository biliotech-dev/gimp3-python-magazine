# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""大きさと配置の計算（core.layout）。標準ライブラリだけで動く。

GIMP を呼ぶ前に、ここで数字だけを決める。数字の計算はテストしやすいから。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Sequence, Tuple, TypeVar

from .safety import check_image_size

T = TypeVar("T")

MM_PER_INCH = 25.4
A4_MM = (210.0, 297.0)


def orientation(width: int, height: int, tolerance: float = 0.02) -> str:
    """縦長なら "portrait"、横長なら "landscape"、ほぼ正方形なら "square"。"""
    if width <= 0 or height <= 0:
        raise ValueError("幅と高さは1以上にしてください")
    ratio = width / height
    if abs(ratio - 1.0) <= tolerance:
        return "square"
    return "landscape" if ratio > 1 else "portrait"


def fit_within(width: int, height: int, max_width: int, max_height: int,
               allow_upscale: bool = False) -> Tuple[int, int]:
    """縦横の比を保ったまま、max_width × max_height の枠に収まる大きさを返す。"""
    if min(width, height, max_width, max_height) <= 0:
        raise ValueError("大きさは1以上にしてください")
    scale = min(max_width / width, max_height / height)
    if scale > 1 and not allow_upscale:
        scale = 1.0
    return max(1, round(width * scale)), max(1, round(height * scale))


def fit_long_edge(width: int, height: int, long_edge: int,
                  allow_upscale: bool = False) -> Tuple[int, int]:
    """長い辺を long_edge にそろえる。long_edge が0なら元の大きさ。"""
    if long_edge == 0:
        return width, height
    return fit_within(width, height, long_edge, long_edge, allow_upscale)


def center_offset(width: int, height: int, box_width: int, box_height: int) -> Tuple[int, int]:
    """枠の真ん中に置くときの、左上の位置。"""
    return (box_width - width) // 2, (box_height - height) // 2


@dataclass(frozen=True)
class Grid:
    sheet_width: int
    sheet_height: int
    cells: List[Tuple[int, int]]   # 各マスの左上（画像を置く枠の左上）
    cell_width: int
    cell_height: int
    label_height: int


def grid_layout(count: int, columns: int, cell_width: int, cell_height: int,
                gap: int = 16, margin: int = 32, label_height: int = 0) -> Grid:
    """count 枚を columns 列で並べたときの、用紙の大きさと各マスの位置。"""
    if count <= 0 or columns <= 0:
        raise ValueError("枚数と列の数は1以上にしてください")
    if min(cell_width, cell_height) <= 0 or min(gap, margin, label_height) < 0:
        raise ValueError("マスの大きさ・すき間が正しくありません")
    columns = min(columns, count)
    rows = -(-count // columns)
    row_h = cell_height + label_height
    sheet_w = margin * 2 + columns * cell_width + (columns - 1) * gap
    sheet_h = margin * 2 + rows * row_h + (rows - 1) * gap
    check_image_size(sheet_w, sheet_h)          # 作る前に、大きすぎないかを確かめる
    cells = []
    for i in range(count):
        r, c = divmod(i, columns)
        cells.append((margin + c * (cell_width + gap), margin + r * (row_h + gap)))
    return Grid(sheet_w, sheet_h, cells, cell_width, cell_height, label_height)


def paginate(items: Sequence[T], per_page: int) -> List[List[T]]:
    """per_page 枚ずつに分ける。"""
    if per_page <= 0:
        raise ValueError("1ページの枚数は1以上にしてください")
    return [list(items[i:i + per_page]) for i in range(0, len(items), per_page)]


def a4_resolution(width: int, height: int) -> float:
    """画像を、向きに合わせた A4 の用紙にちょうど収めるための解像度（dpi）。

    PDF にしたとき、どのページもほぼ A4 の大きさになる。
    """
    short_mm, long_mm = A4_MM
    if orientation(width, height) == "landscape":
        page_w, page_h = long_mm, short_mm
    else:
        page_w, page_h = short_mm, long_mm
    return max(width / (page_w / MM_PER_INCH), height / (page_h / MM_PER_INCH))


# ---- ステップ1-7：複数サイズの指定 -----------------------------------------

MAX_SIZE_ITEMS = 10                    # 1回に作るサイズは10個まで
MIN_EDGE, MAX_EDGE = 16, 10000         # 長い辺の指定の範囲（px）
MIN_SCALE, MAX_SCALE = 0.1, 4.0        # 倍率の指定の範囲
_SPLIT = re.compile(r"[,\s、，]+")
_EDGE_RE = re.compile(r"[0-9]{1,5}")                       # fullmatch で使う
_SCALE_RE = re.compile(r"([0-9]{1,2}(?:\.[0-9]{1,2})?)[xX×]")  # fullmatch で使う


@dataclass(frozen=True)
class SizeSpec:
    kind: str        # "edge"（長い辺のpx）か "scale"（倍率）
    value: float
    suffix: str      # ファイル名の後ろにつける印（_640、@2x）


def parse_size_list(text: str) -> List[SizeSpec]:
    """「1080, 640, 2x」のような指定を読む。数字と「x」以外は受け付けない。

    - 式として評価しない（eval を使わない。T07）
    - 個数と大きさに上限をつける（T03）
    - 同じ指定は1つにまとめる
    """
    if text is None:
        raise ValueError("サイズを1つ以上書いてください")
    text = text.strip()
    if len(text) > 200:
        raise ValueError("サイズの指定が長すぎます（200文字まで）")
    tokens = [t for t in _SPLIT.split(text) if t]
    if not tokens:
        raise ValueError("サイズを1つ以上書いてください")
    specs: List[SizeSpec] = []
    seen = set()
    for t in tokens:
        shown = t[:20]
        if _EDGE_RE.fullmatch(t):
            v = int(t)
            if not MIN_EDGE <= v <= MAX_EDGE:
                raise ValueError(f"長い辺は {MIN_EDGE}〜{MAX_EDGE}px で書いてください: {shown}")
            spec = SizeSpec("edge", float(v), f"_{v}")
        else:
            m = _SCALE_RE.fullmatch(t)
            if not m:
                raise ValueError(f"読めないサイズの指定です（例: 1080 や 2x）: {shown}")
            v = float(m.group(1))
            if not MIN_SCALE <= v <= MAX_SCALE:
                raise ValueError(f"倍率は {MIN_SCALE}〜{MAX_SCALE} 倍で書いてください: {shown}")
            spec = SizeSpec("scale", v, "@" + (f"{v:g}") + "x")
        key = (spec.kind, spec.value)
        if key in seen:
            continue
        seen.add(key)
        specs.append(spec)
    if len(specs) > MAX_SIZE_ITEMS:
        raise ValueError(f"サイズは {MAX_SIZE_ITEMS} 個までです")
    return specs


def size_for(spec: SizeSpec, width: int, height: int) -> Tuple[int, int]:
    """元の大きさに、指定を当てはめた大きさ（拡大になることもある）。"""
    if width <= 0 or height <= 0:
        raise ValueError("幅と高さは1以上にしてください")
    if spec.kind == "edge":
        scale = spec.value / max(width, height)
    else:
        scale = spec.value
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    check_image_size(w, h)
    return w, h


def clip_box(x: int, y: int, w: int, h: int, canvas_w: int, canvas_h: int):
    """(x, y, w, h) の四角を、キャンバスの中に切り詰める。はみ出し全部なら None。"""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(canvas_w, x + w), min(canvas_h, y + h)
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1 - x0, y1 - y0
