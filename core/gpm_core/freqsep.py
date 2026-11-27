# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-36：周波数分離レタッチ一式（手で直すための 2 つの層を作る。GIMP なしで動く部分）。

決まり
- 低い周波数の層（色とむら）＝元をぼかしたもの。高い周波数の層（きめ）＝(元 − 低い層) / 2 + 128
- 高い層は「リニアライト」で重ねる：低い層 + 2 ×（高い層 − 128）＝元。差を半分にするので 8 ビットに収まり、はみ出さない
  （半分にした分の丸めで、元と最大 1/255 ちがうことがある。結果は「目安」として数を出す）
- 3-8（肌をなめらかに）は自動でならす。こちらは層を作るだけで、直すのは人
- 8 ビットより細かい画像（16 ビット・32 ビットなど）は、8 ビットにせず、小数（float）のまま分けて、小数のままくらべる（0.76.1）。
  1.0 を超える明るさも、そのまま残る。くらべる数は、0〜1 を 255 に直した「N/255」で出す
"""
from __future__ import annotations

from array import array
from typing import Sequence, Tuple

MAX_PIXELS = 12_000_000
RADIUS = (1, 64)


class FreqSepError(ValueError):
    pass


MAX_PIXELS_FLOAT = 4_000_000     # 小数で計算するとき（16 ビット・32 ビットの画像）。1 画素に 16 バイト×数枚を使うので小さめ


def check_size(w: int, h: int, eight_bit: bool = True) -> None:
    if w <= 0 or h <= 0:
        raise FreqSepError("レイヤーが空です")
    limit = MAX_PIXELS if eight_bit else MAX_PIXELS_FLOAT
    if w * h > limit:
        more = "" if eight_bit else "（16 ビット・32 ビットの画像は小数で計算するため）"
        raise FreqSepError(f"レイヤーが大きすぎます（{w}×{h}。{limit // 10_000} 万画素まで{more}）。縮めるか、顔のまわりを切りぬいてから使ってください")


def suggest_radius(w: int, h: int) -> int:
    """ぼかしの半径の目安：短い辺の 1/150（2〜20）。顔が画面いっぱいの写真のときの目安で、写真ごとに変える。"""
    return max(2, min(20, round(min(w, h) / 150)))


def check_radius(r: float, w: int, h: int) -> float:
    if not RADIUS[0] <= r <= RADIUS[1]:
        raise FreqSepError(f"ぼかしの半径は {RADIUS[0]}〜{RADIUS[1]} です")
    if r * 4 > min(w, h):
        raise FreqSepError(f"ぼかしの半径 {r:g} は、このレイヤー（{w}×{h}）には大きすぎます（短い辺の 1/4 まで）")
    return float(r)


def high_bytes(orig: bytes, low: bytes, bpp: int = 4) -> bytes:
    """高い層の画素（R'G'B'A 8 ビット）。色は (元 − 低い層) // 2 + 128、透明度は元のまま。"""
    if len(orig) != len(low) or len(orig) % bpp:
        raise FreqSepError("画素の数がちがいます")
    out = bytes((o - l) // 2 + 128 for o, l in zip(orig, low))
    if bpp == 4:
        out = bytearray(out)
        out[3::4] = orig[3::4]
        out = bytes(out)
    return out


def join_linear_light(low: bytes, high: bytes, bpp: int = 4) -> bytes:
    """リニアライトで重ねた結果（確かめ用）。低い層 + 2 ×（高い層 − 128）。"""
    out = bytearray(min(255, max(0, l + 2 * (h - 128))) for l, h in zip(low, high))
    if bpp == 4:
        out[3::4] = low[3::4]
    return bytes(out)


def compare(a: bytes, b: bytes, bpp: int = 4) -> Tuple[int, int]:
    """（いちばん大きいちがい, 1 を超えてちがう画素の数）。透明度はくらべない。"""
    if len(a) != len(b):
        raise FreqSepError("画素の数がちがいます")
    worst, bad = 0, 0
    for i in range(0, len(a), bpp):
        d = max(abs(a[i + k] - b[i + k]) for k in range(min(3, bpp)))
        worst = max(worst, d)
        bad += d > 1
    return worst, bad


EIGHT_BIT = ("u8-linear", "u8-non-linear", "u8-perceptual")
PRECISION_NAMES = {"u8": "8 ビット整数", "u16": "16 ビット整数", "u32": "32 ビット整数",
                   "half": "16 ビット浮動小数点", "float": "32 ビット浮動小数点", "double": "64 ビット浮動小数点"}


def is_eight_bit(precision_nick: str) -> bool:
    return precision_nick in EIGHT_BIT


def precision_label(precision_nick: str) -> str:
    """「u16-linear」→「16 ビット整数（リニア）」。"""
    kind, _, gamma = (precision_nick or "").partition("-")
    name = PRECISION_NAMES.get(kind, precision_nick or "不明")
    g = {"linear": "リニア", "non-linear": "ガンマ", "perceptual": "知覚的"}.get(gamma, gamma)
    return f"{name}（{g}）" if g else name


def high_floats(orig: Sequence[float], low: Sequence[float], bpp: int = 4) -> array:
    """高い層（小数）。色は (元 − 低い層) / 2 + 0.5、透明度は元のまま。切り捨ても、0〜1 への切りつめもしない。"""
    if len(orig) != len(low) or len(orig) % bpp:
        raise FreqSepError("画素の数がちがいます")
    out = array("f", ((o - l) * 0.5 + 0.5 for o, l in zip(orig, low)))
    if bpp == 4:
        out[3::4] = array("f", orig[3::4])
    return out


def join_linear_light_floats(low: Sequence[float], high: Sequence[float], bpp: int = 4) -> array:
    out = array("f", (l + 2.0 * (h - 0.5) for l, h in zip(low, high)))
    if bpp == 4:
        out[3::4] = array("f", low[3::4])
    return out


def compare_floats(a: Sequence[float], b: Sequence[float], bpp: int = 4) -> Tuple[float, int]:
    """小数でくらべる：（いちばん大きいちがいを 255 倍した数, 1/255 を超えてちがう画素の数）。透明度はくらべない。"""
    if len(a) != len(b):
        raise FreqSepError("画素の数がちがいます")
    worst, bad, lim = 0.0, 0, 1.0 / 255
    for i in range(0, len(a), bpp):
        d = max(abs(a[i + k] - b[i + k]) for k in range(min(3, bpp)))
        if d > worst:
            worst = d
        bad += d > lim
    return worst * 255, bad


def spread(values: Sequence[int]) -> float:
    """ばらつき（標準偏差）。層に何が残ったかを見る目安。"""
    n = len(values)
    if not n:
        return 0.0
    m = sum(values) / n
    return (sum((v - m) ** 2 for v in values) / n) ** 0.5
