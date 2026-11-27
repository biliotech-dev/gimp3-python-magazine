# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""画質の比べ方（core.export）。標準ライブラリだけで動く。

ステップ1-17（Web 用プレビュー比較）で使う。

- 品質の指定（「90, 75, 60」）を、eval せずに読む。個数と範囲に上限
- 元の画素と、書き出して読み直した画素の「差」を数える（二乗誤差・PSNR・いちばん大きい差）
- ファイルの大きさを、読みやすい文字にする
"""
from __future__ import annotations

import math
import operator
import re
from typing import List, Optional, Tuple

MAX_QUALITIES = 6
_SPLIT = re.compile(r"[,\s、，]+")
_NUM = re.compile(r"[0-9]{1,3}")          # fullmatch で使う

# 差（-255〜255）の二乗の表。リストの負の番号は後ろから数えるので、
# SQUARES[-d] も d*d になる。1画素ずつの for 文を書かずに、map で数えられる。
SQUARES = [0] * 511
for _d in range(256):
    SQUARES[_d] = _d * _d
    SQUARES[-_d] = _d * _d


def parse_quality_list(text: str) -> List[int]:
    """「90, 75, 60」を [90, 75, 60] にする。1〜100 の整数だけ。6個まで。重なりは1つにする。"""
    if not isinstance(text, str):
        raise ValueError("品質は文字で指定してください")
    if len(text) > 100:
        raise ValueError("品質の指定が長すぎます（100文字まで）")
    parts = [p for p in _SPLIT.split(text.strip()) if p]
    if not parts:
        raise ValueError("品質を1つ以上指定してください（例：90, 75, 60）")
    out: List[int] = []
    for p in parts:
        if not _NUM.fullmatch(p):
            raise ValueError(f"品質は 1〜100 の整数で書いてください：{p[:10]}")
        q = int(p)
        if not 1 <= q <= 100:
            raise ValueError(f"品質は 1〜100 です：{q}")
        if q not in out:
            out.append(q)
    if len(out) > MAX_QUALITIES:
        raise ValueError(f"品質は {MAX_QUALITIES} 個までです")
    return sorted(out, reverse=True)


def _check_pair(a: bytes, b: bytes) -> None:
    if len(a) != len(b):
        raise ValueError("比べる2つの画素の数が違います")
    if not a:
        raise ValueError("比べる画素がありません")


def squared_error(a: bytes, b: bytes) -> int:
    """同じ並びの画素（1色1バイト）どうしの、差の二乗の合計。"""
    _check_pair(a, b)
    return sum(map(SQUARES.__getitem__, map(operator.sub, a, b)))


def max_difference(a: bytes, b: bytes) -> int:
    """いちばん大きい差（0〜255）。"""
    _check_pair(a, b)
    return max(map(abs, map(operator.sub, a, b)))


def psnr(a: bytes, b: bytes) -> float:
    """PSNR（dB）。大きいほど元に近い。まったく同じなら inf（無限大）。"""
    se = squared_error(a, b)
    if se == 0:
        return math.inf
    mse = se / len(a)
    return 10 * math.log10(255 * 255 / mse)


def psnr_text(value: float) -> str:
    return "差なし" if math.isinf(value) else f"{value:.1f}dB"


def size_text(n: int) -> str:
    """バイト数を「111.4KB」「1.20MB」にする（1KB＝1024バイト）。"""
    if n < 1024:
        return f"{n}B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f}KB"
    return f"{n / 1024 / 1024:.2f}MB"


def compare_box(width: int, height: int, size: int,
                selection: Optional[Tuple[int, int, int, int]] = None) -> Tuple[int, int, int, int]:
    """拡大して見比べる四角 (x, y, w, h)。

    選択範囲 (x, y, w, h) があればその真ん中、なければ画像の真ん中から、size 四方を取る。
    画像より大きければ、画像に収まるところまで小さくする。
    """
    if not 16 <= size <= 1000:
        raise ValueError("見比べる大きさは 16〜1000px です")
    w, h = min(size, width), min(size, height)
    if selection is not None:
        sx, sy, sw, sh = selection
        cx, cy = sx + sw // 2, sy + sh // 2
    else:
        cx, cy = width // 2, height // 2
    x = min(max(0, cx - w // 2), width - w)
    y = min(max(0, cy - h // 2), height - h)
    return x, y, w, h
