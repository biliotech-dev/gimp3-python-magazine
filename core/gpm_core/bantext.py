# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-44：指定した枠に用意した訳文を乗せる（OCR と自動翻訳は動かさない。GIMP なしで動く）。

- 使う人が指定した枠の周りの画素から平均的な地色を拾い、単色の覆いレイヤーを作る
- 用意した訳文の文字を確かめ、枠の中に置く目安を出す。OCR も自動翻訳も文字消しモデルも使わない
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from . import selectai as S
from . import text as T

MAX_PIXELS = 1_000_000
MAX_TEXT = 80
MIN_BOX = 8
NOTE = ("結果は目安です。このツールは OCR・自動翻訳・文字消しモデルを動かしていません。"
        "指定した枠の周りの色で単色の覆いを作り、用意した訳文を乗せただけです。"
        "柄のある背景にはなじみません。最後は、自分の目で確かめてください")


class BanTextError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise BanTextError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise BanTextError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_translate() -> None:
    raise BanTextError("OCR・自動翻訳・文字消しモデルは動かしません。枠と訳文は使う人が用意してください")


def check_box(w: int, h: int, bx: int, by: int, bw: int, bh: int) -> Tuple[int, int, int, int]:
    check_size(w, h)
    bx, by, bw, bh = int(bx), int(by), int(bw), int(bh)
    if bw < MIN_BOX or bh < MIN_BOX:
        raise BanTextError(f"枠の大きさは {MIN_BOX}×{MIN_BOX} 画素以上にしてください")
    if bx < 0 or by < 0 or bx + bw > w or by + bh > h:
        raise BanTextError("枠が画像の外に出ています")
    return bx, by, bw, bh


def check_translated(raw: str) -> str:
    try:
        return T.check_user_text("用意した訳文", raw, MAX_TEXT, allow_newline=False)
    except T.TextError as e:
        raise BanTextError(str(e)) from None


def naive_no_cover(data: bytes, w: int, h: int, bx: int, by: int, bw: int, bh: int) -> bytes:
    """失敗の見本：元の文字の枠を覆わず、透明のまま返す（新しい文字と重なる）。"""
    check_box(w, h, bx, by, bw, bh)
    return bytes(w * h * 4)


def sample_border_color(data: bytes, w: int, h: int, bx: int, by: int, bw: int, bh: int) -> Tuple[int, int, int]:
    """枠の外側 1 画素（なければ枠のふち）から中央値の色を取る。"""
    check_box(w, h, bx, by, bw, bh)
    if len(data) != w * h * 4:
        raise BanTextError("画素の数が合いません")
    rs: List[int] = []
    gs: List[int] = []
    bs: List[int] = []

    def add(x: int, y: int) -> None:
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 4
            if data[i + 3] >= 8:
                rs.append(data[i])
                gs.append(data[i + 1])
                bs.append(data[i + 2])

    x0, y0 = max(0, bx - 1), max(0, by - 1)
    x1, y1 = min(w - 1, bx + bw), min(h - 1, by + bh)
    for x in range(x0, x1 + 1):
        add(x, y0)
        add(x, y1)
    for y in range(y0 + 1, y1):
        add(x0, y)
        add(x1, y)
    if not rs:
        return (245, 245, 245)
    rs.sort()
    gs.sort()
    bs.sort()
    m = len(rs) // 2
    return rs[m], gs[m], bs[m]


def make_patch(data: bytes, w: int, h: int, bx: int, by: int, bw: int, bh: int) -> Tuple[bytes, Tuple[int, int, int]]:
    """枠の中だけを周りの色で塗った RGBA レイヤー（枠の外は透明）を返す。"""
    bx, by, bw, bh = check_box(w, h, bx, by, bw, bh)
    rgb = sample_border_color(data, w, h, bx, by, bw, bh)
    out = bytearray(w * h * 4)
    fill = bytes((rgb[0], rgb[1], rgb[2], 255))
    for y in range(by, by + bh):
        for x in range(bx, bx + bw):
            i = (y * w + x) * 4
            out[i:i + 4] = fill
    return bytes(out), rgb


def text_color_for(rgb: Tuple[int, int, int]) -> str:
    luma = (rgb[0] * 3 + rgb[1] * 6 + rgb[2]) // 10
    return "#111111" if luma >= 128 else "#FFFFFF"


def describe(bx: int, by: int, bw: int, bh: int, rgb: Tuple[int, int, int]) -> str:
    return (f"枠 ({bx}, {by}) {bw}×{bh} を色 {rgb} で覆い、用意した訳文を乗せました"
            "（OCR・自動翻訳は動かしていない）")
