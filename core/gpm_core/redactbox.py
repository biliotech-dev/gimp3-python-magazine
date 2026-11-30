# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-56：人が指定した枠を黒く塗りつぶして隠す（OCR や自動検出は使わない。GIMP なしで動く）。"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MIN_BOX = 8
NOTE = ("結果は目安です。このツールは OCR や個人情報の自動検出モデルを使いません。"
        "人が指定した枠だけを黒く塗りつぶしただけです。枠の外に個人情報が残っていないか、"
        "また元のレイヤーや履歴を残さずメタデータなしで書き出しているかを自分の目で確かめてください")


class RedactBoxError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや OCR 呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_ocr() -> None:
    raise RedactBoxError("OCR や個人情報の自動検出モデルは使いません。隠す枠は人が指定してください")


def naive_blur_instead(bw: int, bh: int) -> str:
    """失敗の見本：ぼかしをかけただけで確実に隠れたと言い切ってしまう。"""
    return f"ぼかしをかけました（枠 {bw}×{bh}）"


def check_box(w: int, h: int, bx: int, by: int, bw: int, bh: int) -> Tuple[int, int, int, int]:
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        raise RedactBoxError(f"画像が大きすぎます（{MAX_PIXELS:,} 画素まで）")
    if bw < MIN_BOX or bh < MIN_BOX:
        raise RedactBoxError(f"枠は幅 {MIN_BOX} 画素・高さ {MIN_BOX} 画素以上にしてください")
    if bx < 0 or by < 0 or bx + bw > w or by + bh > h:
        raise RedactBoxError("枠が画像の外に出ています")
    return int(bx), int(by), int(bw), int(bh)


def fill_box_rgba(data: bytes, w: int, h: int, bx: int, by: int, bw: int, bh: int,
                  color: Tuple[int, int, int, int] = (16, 16, 20, 255)) -> bytes:
    if len(data) != w * h * 4:
        raise RedactBoxError("画素の列の長さが、幅と高さに合いません")
    bx, by, bw, bh = check_box(w, h, bx, by, bw, bh)
    out = bytearray(data)
    px = bytes(color)
    for y in range(by, by + bh):
        row = (y * w + bx) * 4
        out[row:row + bw * 4] = px * bw
    return bytes(out)


def describe(bx: int, by: int, bw: int, bh: int) -> List[str]:
    return [
        f"枠 ({bx}, {by}) {bw}×{bh} を単色で塗りつぶす準備をしました（OCR・自動検出は使わない）",
        NOTE,
    ]
