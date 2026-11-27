# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""測った長さ・角度を表にする（core.io）。標準ライブラリだけで動く。

ステップ1-22（測定ログ）で使う。

- 角度は、右向きを 0 度とし、画面の上へ回る向きを＋にする（-180〜180 度）。
  画像の y は下向きに増えるので、math.atan2(dy, dx) のままだと上下が逆になる
- mm は、画像の解像度（dpi）から換算する。解像度が違えば、同じピクセル数でも mm は変わる
- CSV に書くときは report.safe_cell で、式として動く文字を無効にする
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from .layers import clean_label

MAX_ROWS = 1000
MIN_DPI, MAX_DPI = 1.0, 65536.0
HEADER = ("種類", "名前", "番号", "x1", "y1", "x2", "y2",
          "直線の距離(px)", "線の長さ(px)", "角度(度)", "幅(px)", "高さ(px)",
          "直線の距離(mm)", "線の長さ(mm)", "幅(mm)", "高さ(mm)", "解像度(dpi)")


def angle_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    """右向き 0 度、画面の上へ回る向きが＋（-180〜180）。"""
    return math.degrees(math.atan2(-(y2 - y1), x2 - x1))


def distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def check_dpi(dpi) -> float:
    if isinstance(dpi, bool) or not isinstance(dpi, (int, float)) or not MIN_DPI <= dpi <= MAX_DPI:
        raise ValueError("画像の解像度が正しくありません")
    return float(dpi)


def px_to_mm(px: float, dpi: float) -> float:
    return px * 25.4 / check_dpi(dpi)


def anchors(controlpoints: Sequence[float]) -> List[Tuple[float, float]]:
    """ベジエの制御点（入り・点・出の3つずつ）から、点（アンカー）だけを取り出す。"""
    if len(controlpoints) % 6:
        raise ValueError("パスの点の数が正しくありません")
    return [(controlpoints[i + 2], controlpoints[i + 3]) for i in range(0, len(controlpoints), 6)]


def _r(v: Optional[float], n: int = 2) -> str:
    return "" if v is None else f"{v:.{n}f}"


def stroke_row(path_name: str, number: int, controlpoints: Sequence[float],
               length_px: float, dpi: float) -> List[str]:
    pts = anchors(controlpoints)
    if len(pts) < 2:
        raise ValueError("点が2つ以上あるパスだけを測ります")
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    d = distance(x1, y1, x2, y2)
    return ["パス", clean_label(path_name, 60), str(number), _r(x1), _r(y1), _r(x2), _r(y2),
            _r(d), _r(length_px), _r(angle_deg(x1, y1, x2, y2)), "", "",
            _r(px_to_mm(d, dpi)), _r(px_to_mm(length_px, dpi)), "", "", _r(dpi, 1)]


def selection_row(x1: int, y1: int, x2: int, y2: int, dpi: float) -> List[str]:
    w, h = x2 - x1, y2 - y1
    return ["選択範囲", "", "1", str(x1), str(y1), str(x2), str(y2),
            "", "", "", str(w), str(h), "", "", _r(px_to_mm(w, dpi)), _r(px_to_mm(h, dpi)), _r(dpi, 1)]


def log_name(image_name: str) -> str:
    stem = image_name.rsplit(".", 1)[0] if "." in image_name else image_name
    return "測定ログ-" + (clean_label(stem, 40) or "画像") + ".csv"
