# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-15：アートボード（GIMP がなくても動く部分）。

GIMP 3.2 にはアートボード（1 枚の画像の中の、大きさのちがう複数の画面）がない。
このツールでは「いちばん上の段のレイヤーグループ 1 つ」を 1 枚のアートボードとして扱う。
アートボードの四角は、グループの中のいちばん下のレイヤー（台紙）の四角で決める。
グループ全体の大きさでは決めない（はみ出した文字や影で、大きさが変わってしまうため）。
"""
from __future__ import annotations

from collections import namedtuple
from typing import Dict, List, Optional, Sequence, Tuple

from .safety import check_image_size, safe_filename

MAX_BOARDS = 50                 # 1 回に書き出すアートボードの数
MAX_SIDE = 12000                # 台紙の一辺
MAX_PIXELS = 50_000_000         # 台紙の画素の数
GAP = 100                       # 新しいアートボードを置くときの、となりとのすきま
PRESETS: Dict[str, Tuple[str, int, int]] = {
    "square": ("正方形の投稿 1080×1080", 1080, 1080),
    "portrait": ("縦長の投稿 1080×1350", 1080, 1350),
    "story": ("ストーリー 1080×1920", 1080, 1920),
    "wide": ("横長 1920×1080", 1920, 1080),
    "x-card": ("X のカード 1200×675", 1200, 675),
}

Board = namedtuple("Board", "name x y w h")


class BoardError(ValueError):
    pass


def make_board(name: str, frame: Optional[Tuple[int, int, int, int]]) -> Board:
    """グループの名前と台紙の四角（x, y, 幅, 高さ）から、アートボードを作る。台紙がなければ断る。"""
    if frame is None:
        raise BoardError(f"「{name}」に台紙がありません。グループのいちばん下に、ふつうのレイヤーを 1 枚置いてください")
    x, y, w, h = (int(v) for v in frame)
    try:
        check_image_size(w, h, max_pixels=MAX_PIXELS, max_side=MAX_SIDE)
    except ValueError as e:
        raise BoardError(f"「{name}」の台紙が大きすぎます（{e}）") from None
    return Board(name, x, y, w, h)


def check_count(n: int) -> None:
    if n == 0:
        raise BoardError("アートボードがありません。いちばん上の段に、レイヤーグループを作ってください")
    if n > MAX_BOARDS:
        raise BoardError(f"アートボードが {n} 枚あります。1 回に {MAX_BOARDS} 枚までです")


def file_stem(name: str) -> str:
    """グループの名前から、ファイルの名前（拡張子なし）を作る。フォルダの区切りや「..」は残さない。"""
    stem = safe_filename(name.replace("..", "_"), default="artboard")
    return stem[:120]


def overlaps(boards: Sequence[Board]) -> List[Tuple[str, str]]:
    """重なっているアートボードの組。書き出しには関係しないが、画面で見分けにくいので知らせる。"""
    out = []
    for i, a in enumerate(boards):
        for b in boards[i + 1:]:
            if a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h:
                out.append((a.name, b.name))
    return out


def next_slot(boards: Sequence[Board], top: int = 0) -> Tuple[int, int]:
    """新しいアートボードを置く左上。いまあるものの右に、GAP だけあけて並べる。"""
    if not boards:
        return 0, top
    return max(b.x + b.w for b in boards) + GAP, min(b.y for b in boards)


def canvas_for(boards: Sequence[Board]) -> Tuple[int, int, int, int]:
    """全部のアートボードが入るキャンバス（x, y, 幅, 高さ）。"""
    x1 = min(b.x for b in boards)
    y1 = min(b.y for b in boards)
    x2 = max(b.x + b.w for b in boards)
    y2 = max(b.y + b.h for b in boards)
    return x1, y1, x2 - x1, y2 - y1


def describe(b: Board) -> str:
    return f"{b.name}（{b.w}×{b.h}、位置 {b.x},{b.y}）"
