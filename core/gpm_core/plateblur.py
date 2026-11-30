# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-55：人が指定した枠に粗いブロックモザイクをかける（顔・ナンバーを自動では探さない。GIMP なしで動く）。"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MIN_TILE = 4
MAX_TILE = 24
NOTE = ("結果は目安です。このツールは顔や車のナンバーを自動で探しません。"
        "人が指定した枠だけをブロックモザイクにしただけです。"
        "枠の外に見落としがないか、また公開してよい画像かを自分の目で確かめてください")


class PlateBlurError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_detector() -> None:
    raise PlateBlurError("顔や車のナンバーを自動で探すモデル（OpenCV 等）は使いません。枠は人が指定してください")


def naive_skip_check(bw: int, bh: int) -> str:
    """失敗の見本：枠の大きさや見落としを確かめずに『隠しました』と言い切る。"""
    return f"隠しました（枠 {bw}×{bh}）"


def check_params(w: int, h: int, bx: int, by: int, bw: int, bh: int, tile: int) -> Tuple[int, int, int, int, int]:
    if w < 1 or h < 1 or w * h > MAX_PIXELS:
        raise PlateBlurError(f"画像が大きすぎます（{MAX_PIXELS:,} 画素まで）")
    bx, by, bw, bh, tile = int(bx), int(by), int(bw), int(bh), int(tile)
    if bw < 8 or bh < 8:
        raise PlateBlurError("枠は幅 8 画素・高さ 8 画素以上にしてください")
    if bx < 0 or by < 0 or bx + bw > w or by + bh > h:
        raise PlateBlurError("枠が画像の外に出ています")
    if tile < MIN_TILE or tile > MAX_TILE:
        raise PlateBlurError(f"ブロックの大きさは {MIN_TILE}〜{MAX_TILE} 画素にしてください")
    return bx, by, bw, bh, tile


def mosaic_rgba(data: bytes, w: int, h: int, bx: int, by: int, bw: int, bh: int, tile: int = 8) -> bytes:
    """指定枠 (bx, by, bw, bh) の中を tile×tile ごとの平均色で塗りつぶした新しい RGBA 列を返す。"""
    bx, by, bw, bh, tile = check_params(w, h, bx, by, bw, bh, tile)
    if len(data) != w * h * 4:
        raise PlateBlurError("画素の列の長さが、幅と高さに合いません")
    out = bytearray(data)
    for ty in range(by, by + bh, tile):
        y1 = min(ty + tile, by + bh)
        for tx in range(bx, bx + bw, tile):
            x1 = min(tx + tile, bx + bw)
            sr = sg = sb = sa = cnt = 0
            for yy in range(ty, y1):
                for xx in range(tx, x1):
                    i = (yy * w + xx) * 4
                    sr += data[i]
                    sg += data[i + 1]
                    sb += data[i + 2]
                    sa += data[i + 3]
                    cnt += 1
            avg = bytes((sr // cnt, sg // cnt, sb // cnt, sa // cnt))
            for yy in range(ty, y1):
                for xx in range(tx, x1):
                    i = (yy * w + xx) * 4
                    out[i:i + 4] = avg
    return bytes(out)


def describe(bx: int, by: int, bw: int, bh: int, tile: int) -> List[str]:
    return [
        f"枠 ({bx}, {by}) {bw}×{bh} を {tile}px ブロックのモザイクにしました（自動検出は使わない）",
        NOTE,
    ]
