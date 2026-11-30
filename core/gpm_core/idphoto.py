# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-46：指定した枠を決めた縦横比で切り抜く（顔を探すモデルは使わない。GIMP なしで動く）。"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
PRESETS: Dict[str, Tuple[int, int, str]] = {
    "30x40": (3, 4, "30×40mm の縦横比（3:4）"),
    "35x45": (7, 9, "35×45mm の縦横比（7:9）"),
    "1x1": (1, 1, "正方形（1:1）"),
}
NOTE = ("結果は目安です。このツールは顔を自動で探すモデルを使っていません。"
        "人が指定した枠を決めた縦横比で切り抜いただけです。"
        "提出用の規格は公式の案内を確かめ、公開・提出の前に自分の目で確認してください")


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや有料 API、外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


class IdPhotoError(ValueError):
    pass


def refuse_face_model(path: Optional[str] = None) -> None:
    """顔検出モデルや AI 呼び出しは動かさない。"""
    S.refuse_real_model(path)
    raise IdPhotoError("顔を自動で探すモデル（OpenCV や MediaPipe など）は使いません。枠は人が指定してください")


def naive_stretch(w: int, h: int, rw: int, rh: int) -> Tuple[int, int, str]:
    """失敗の見本：切り抜かず、元の絵全体を縦横比へ引き伸ばす（形がゆがむ）。"""
    return rw * 20, rh * 20, f"{w}×{h} を引き伸ばした"


def fit_aspect_box(w: int, h: int, bx: int, by: int, bw: int, bh: int,
                   preset: str = "30x40") -> Tuple[int, int, int, int]:
    """人が指定した枠の内側で、決めた縦横比の切り抜き枠を中心合わせで求める。"""
    if w < 1 or h < 1 or w * h > MAX_PIXELS:
        raise IdPhotoError(f"画像が大きすぎます（{MAX_PIXELS:,} 画素まで）")
    if preset not in PRESETS:
        raise IdPhotoError("縦横比の組は 30x40・35x45・1x1 のどれかにしてください")
    if bw < 8 or bh < 8:
        raise IdPhotoError("枠は幅 8 画素・高さ 8 画素以上にしてください")
    if bx < 0 or by < 0 or bx + bw > w or by + bh > h:
        raise IdPhotoError("枠が画像の外に出ています")
    rw, rh, _ = PRESETS[preset]
    if bw * rh >= bh * rw:
        cw = max(4, (bh * rw) // rh)
        ch = bh
    else:
        cw = bw
        ch = max(4, (bw * rh) // rw)
    cx = bx + (bw - cw) // 2
    cy = by + (bh - ch) // 2
    return cx, cy, cw, ch


def crop_rgba(data: bytes, w: int, h: int, box: Tuple[int, int, int, int]) -> bytes:
    """指定した枠 (x, y, cw, ch) の RGBA 画素を切り出す。"""
    cx, cy, cw, ch = box
    if len(data) != w * h * 4:
        raise IdPhotoError("画素の列の長さが、幅と高さに合いません")
    if cx < 0 or cy < 0 or cw < 1 or ch < 1 or cx + cw > w or cy + ch > h:
        raise IdPhotoError("切り抜き枠が画像の外に出ています")
    out = bytearray(cw * ch * 4)
    for yy in range(ch):
        src0 = ((cy + yy) * w + cx) * 4
        dst0 = yy * cw * 4
        out[dst0:dst0 + cw * 4] = data[src0:src0 + cw * 4]
    return bytes(out)


def describe(box: Tuple[int, int, int, int], preset: str) -> List[str]:
    cx, cy, cw, ch = box
    _, _, label = PRESETS[preset]
    return [
        f"枠 ({cx}, {cy}) {cw}×{ch} を {label} で切り抜く準備をしました（顔検出は使わない）",
        NOTE,
    ]
