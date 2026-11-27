# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-18：ダブルトーン（墨と、もう 1 色のインキで刷ったような見た目）。GIMP なしで動く。

- 明るさ（Y'）から、墨とインキ 2 のかかり方（0〜1）を決める
- 紙の白から、インキの色をかけ算で引いていく（明るさがまっすぐな値で計算する）
- 256 段の表を作り、bytes.translate で 1 回に直す（画素ごとの Python の計算はしない）
- 見た目の再現だけ。印刷用のダブルトーンのデータ（2 版の分版）は作らない
"""
import re
from typing import Dict, Tuple

BLACK = "#231f20"                       # 墨（真っ黒ではなく、少し明るい黒にする）
GAMMA_K = 1.6                           # 墨は暗いところから入る
GAMMA_2 = 0.8                           # インキ 2 は中間の明るさから入る
PRESETS: Dict[str, Tuple[str, str]] = {
    "blue": ("墨＋青", "#1f4e8c"),
    "sepia": ("墨＋セピア", "#9c6b30"),
    "red": ("墨＋赤", "#c0392b"),
}
MAX_PIXELS = 40_000_000
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


class DuotoneError(ValueError):
    pass


def check_color(text: str) -> str:
    s = str(text).strip()
    if len(s) > 7 or not _HEX.fullmatch(s):
        raise DuotoneError(f"インキの色は #1f4e8c のように書いてください（いま：{s[:20]!r}）")
    s = s.lower()
    if _luma(_rgb(s)) > 0.9:
        raise DuotoneError(f"インキの色 {s} は白に近すぎて、見た目が変わりません")
    return s


def check_strength(n: int) -> int:
    if not 0 <= int(n) <= 100:
        raise DuotoneError("インキ 2 の濃さは 0〜100 にしてください")
    return int(n)


def check_pixels(w: int, h: int) -> None:
    if w * h > MAX_PIXELS:
        raise DuotoneError(f"レイヤーが大きすぎます（{w}×{h}。{MAX_PIXELS // 10_000:,} 万画素まで）")


def pick(preset: str, custom: str) -> Tuple[str, str]:
    """（名前, 色）を返す。preset が custom なら、custom の色を使う。"""
    if preset == "custom":
        c = check_color(custom)
        return f"墨＋{c}", c
    if preset not in PRESETS:
        raise DuotoneError(f"知らない組み合わせです: {str(preset)[:20]}")
    return PRESETS[preset]


def _rgb(h: str) -> Tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _enc(v: float) -> int:
    v = min(max(v, 0.0), 1.0)
    s = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return int(round(s * 255))


def _luma(rgb) -> float:
    r, g, b = (_lin(c / 255) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def tables(ink: str, strength: int = 100) -> Tuple[bytes, bytes, bytes]:
    """明るさ 0〜255 → R・G・B の 3 つの表（bytes.translate 用）。"""
    k = [_lin(c / 255) for c in _rgb(BLACK)]
    i2 = [_lin(c / 255) for c in _rgb(check_color(ink))]
    s = check_strength(strength) / 100
    out = ([], [], [])
    for y in range(256):
        t = 1 - y / 255                                   # 暗さ（紙の白で 0、黒で 1）
        ck, c2 = t ** GAMMA_K, s * t ** GAMMA_2
        for ch in range(3):
            lin = (1 - ck * (1 - k[ch])) * (1 - c2 * (1 - i2[ch]))   # 紙の白から、インキをかけ算で引く
            out[ch].append(_enc(lin))
    return bytes(out[0]), bytes(out[1]), bytes(out[2])


def apply(gray_alpha: bytes, tabs: Tuple[bytes, bytes, bytes]) -> bytes:
    """Y'A u8 の画素 → R'G'B'A u8 の画素。透明さは、そのまま残す。"""
    data = bytes(gray_alpha)
    if len(data) % 2:
        raise DuotoneError("画素のデータの長さが合いません")
    y, a = data[0::2], data[1::2]
    out = bytearray(len(data) * 2)
    out[0::4] = y.translate(tabs[0])
    out[1::4] = y.translate(tabs[1])
    out[2::4] = y.translate(tabs[2])
    out[3::4] = a
    return bytes(out)
