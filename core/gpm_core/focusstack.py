# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-16：ピントの合った画素を重ねる（深さのモデルは使わない・位置は自動では合わせない）。"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import focus as F
from . import selectai as S

MAX_PIXELS = 1_000_000
MIN_LAYERS, MAX_LAYERS = 2, 6
NOTE = "結果は目安です。このツールは深さのモデルを動かしていません。位置も自動では合わせていません。各レイヤーでいちばんくっきりした画素を選んだだけです。最後は、自分の目で確かめてください"


class FocusStackError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise FocusStackError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise FocusStackError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def check_layers(sizes: Sequence[Tuple[int, int]]) -> Tuple[int, int]:
    if not MIN_LAYERS <= len(sizes) <= MAX_LAYERS:
        raise FocusStackError(f"ピントの違うレイヤーを {MIN_LAYERS}〜{MAX_LAYERS} 枚選んでください（いまは {len(sizes)} 枚）")
    w, h = sizes[0]
    check_size(w, h)
    if any(s != (w, h) for s in sizes):
        raise FocusStackError("レイヤーの大きさがそろっていません。同じ大きさの絵を、先に位置を合わせてから選んでください")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    """深さのモデルや、外の重ね合わせのツールは使わない。"""
    S.refuse_real_model(path)


def sharpness(data: bytes, w: int, h: int) -> List[float]:
    """明るさのラプラシアンの大きさ（ステップ3-5 と同じ計算。選択範囲は作らない）。"""
    check_size(w, h)
    lum, _alpha = F.gray(data, w, h, 4)
    return F.box_mean(F.laplacian(lum, w, h), w, h, 1)


def naive_average(layers: Sequence[bytes], w: int, h: int) -> bytes:
    """失敗の見本：全部のレイヤーを平均する（どこも少しぼやける）。"""
    check_layers([(w, h)] * len(layers))
    n = w * h
    acc = [0, 0, 0, 0]
    out = bytearray(n * 4)
    k = len(layers)
    for i in range(n):
        r = g = b = a = 0
        for data in layers:
            p = i * 4
            r += data[p]; g += data[p + 1]; b += data[p + 2]; a += data[p + 3]
        out[i * 4:i * 4 + 4] = bytes((r // k, g // k, b // k, a // k))
    return bytes(out)


def stack_sharpest(layers: Sequence[bytes], w: int, h: int) -> bytes:
    """画素ごとに、ラプラシアンがいちばん大きいレイヤーの色を使う。"""
    check_layers([(w, h)] * len(layers))
    n = w * h
    scores = [sharpness(data, w, h) for data in layers]
    out = bytearray(n * 4)
    for i in range(n):
        best = 0
        best_s = -1.0
        for k, data in enumerate(layers):
            if data[i * 4 + 3] < 128:
                continue
            s = scores[k][i]
            if s > best_s:
                best_s = s
                best = k
        out[i * 4:i * 4 + 4] = layers[best][i * 4:i * 4 + 4]
    return bytes(out)


def describe(n: int, w: int, h: int) -> str:
    return f"ピントの違うレイヤー {n} 枚を重ねる（{w}×{h}。位置は自動では合わせない）"
