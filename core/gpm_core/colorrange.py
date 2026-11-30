# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""色域指定（明るさ・色合い・見本の色で選択範囲を作る）の決まり（core.platform）。標準ライブラリだけで動く。

ステップ1-23 で使う。

- 明るさのプリセットは、Y'（見た目の明るさ。GEGL の "Y' u8"）で決める。HSV の V（明度）ではない
  （V は、いちばん強い色の値なので、真っ青 #0000FF も V＝1 になる）
- 色合いのプリセットは、HSV の H（色相）で決める。赤は 0 度をまたぐので、330 度〜30 度とする
- 色の薄いもの（彩度 S が 0.15 未満）と、ほとんど黒（V が 0.10 未満）は、色合いのプリセットに入れない
- 見本の色は、利用者が写真から選んだ色（描画色、または選択範囲の平均）。肌などを選ぶときは、これを使う。
  決まった「肌の色」の範囲は持たない（決まった範囲は、写真の人や光によって外れるため）。
  見本の色相・彩度・明度から、前後の幅に入る画素を選ぶ。灰色に近い見本では、色相は見ない
- 半分より透明な画素は選ばない
"""
from __future__ import annotations

import colorsys
from array import array
from typing import Dict, Tuple

MIN_HUE_SAT = 0.15
MIN_HUE_VAL = 0.10
GRAY_SAT = 0.05                  # 見本の彩度がこれ未満なら、色相を見ない（灰色の色相は決まらない）
HUE_WIDTH = (1.0, 90.0, 10.0)    # 見本の色相の前後の幅（度）：最小・最大・最初の値
SAT_WIDTH = (0.01, 1.0, 0.15)    # 彩度の前後の幅（0〜1）
VAL_WIDTH = (0.01, 1.0, 0.25)    # 明度の前後の幅（0〜1）
MAX_PIXELS = 16_000_000          # 1回に調べる画素の上限（大きすぎる画像で止まらないように）
ALPHA_MIN = 128

# id → (表示名, 種類, 範囲)
PRESETS: Dict[str, Tuple[str, str, Tuple[float, float]]] = {
    "highlights": ("ハイライト（明るいところ）", "luma", (192, 255)),
    "midtones": ("中間調", "luma", (85, 170)),
    "shadows": ("シャドウ（暗いところ）", "luma", (0, 64)),
    "reds": ("赤系", "hue", (330.0, 30.0)),
    "yellows": ("黄系", "hue", (30.0, 90.0)),
    "greens": ("緑系", "hue", (90.0, 150.0)),
    "cyans": ("水色系", "hue", (150.0, 210.0)),
    "blues": ("青系", "hue", (210.0, 270.0)),
    "magentas": ("赤紫系", "hue", (270.0, 330.0)),
    "sample-fg": ("見本の色に近い色（描画色から）", "sample", (0.0, 0.0)),
    "sample-sel": ("見本の色に近い色（選択範囲の平均から）", "sample", (0.0, 0.0)),
}

# id → 説明（設定の画面の補足）。書いていないものは空
HELP: Dict[str, str] = {
    "sample-fg": "先にスポイト（色を拾うツール）で、写真の中の選びたい色（肌など）をクリックして、描画色にしておきます",
    "sample-sel": "先に、写真の中の選びたいところ（肌など）を小さく囲んでおきます。その平均の色を見本にします",
}


def check_preset(preset) -> str:
    if preset not in PRESETS:
        raise ValueError(f"知らないプリセットです: {str(preset)[:20]}")
    return preset


def kind(preset: str) -> str:
    return PRESETS[check_preset(preset)][1]


def check_pixels(width: int, height: int) -> None:
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise ValueError(f"調べる範囲が大きすぎます（{MAX_PIXELS:,} 画素まで）")


def luma_table(preset: str) -> bytes:
    """Y'（0〜255）→ 選ぶなら 255、選ばないなら 0 の表。"""
    name, k, (lo, hi) = PRESETS[check_preset(preset)]
    if k != "luma":
        raise ValueError("明るさのプリセットではありません")
    return bytes(255 if lo <= y <= hi else 0 for y in range(256))


ALPHA_TABLE = bytes(255 if a >= ALPHA_MIN else 0 for a in range(256))


def hue_in(h_deg: float, lo: float, hi: float) -> bool:
    """lo 以上 hi 未満。lo > hi なら 0 度をまたぐ（例：330〜30）。"""
    h = h_deg % 360.0
    return lo <= h < hi if lo <= hi else (h >= lo or h < hi)


def hue_distance(a_deg: float, b_deg: float) -> float:
    """2つの色相の近さ（度）。0 度と 360 度は同じなので、遠回りしない（350 度と 10 度は 20 度）。"""
    d = abs(a_deg - b_deg) % 360.0
    return min(d, 360.0 - d)


def check_widths(hue_w: float, sat_w: float, val_w: float) -> Tuple[float, float, float]:
    out = []
    for name, value, (lo, hi, _d) in (("色相の幅", hue_w, HUE_WIDTH), ("彩度の幅", sat_w, SAT_WIDTH),
                                      ("明度の幅", val_w, VAL_WIDTH)):
        if not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise ValueError(f"{name}は {lo:g}〜{hi:g} にしてください")
        out.append(float(value))
    return out[0], out[1], out[2]


def sample_from_rgb(r: int, g: int, b: int) -> Tuple[float, float, float]:
    """見本の色（0〜255 の R'G'B'）→ HSV（h は度、s・v は 0〜1）。"""
    for c in (r, g, b):
        if not isinstance(c, int) or not 0 <= c <= 255:
            raise ValueError("見本の色は 0〜255 の整数で渡してください")
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    return h * 360.0, s, v


def near_sample(h: float, s: float, v: float, sample, widths) -> bool:
    """h・s・v は 0〜1（GEGL の "HSV float"）。sample は sample_from_rgb の結果、widths は check_widths の結果。"""
    sh, ss, sv = sample
    hue_w, sat_w, val_w = widths
    if abs(s - ss) > sat_w or abs(v - sv) > val_w:
        return False
    return ss < GRAY_SAT or hue_distance(h * 360.0, sh) <= hue_w


def match_hsv(h: float, s: float, v: float, preset: str, sample=None, widths=None) -> bool:
    """h・s・v は 0〜1（GEGL の "HSV float" と同じ）。"""
    name, k, rng = PRESETS[check_preset(preset)]
    if k == "hue":
        return s >= MIN_HUE_SAT and v >= MIN_HUE_VAL and hue_in(h * 360.0, *rng)
    if k == "sample":
        if sample is None or widths is None:
            raise ValueError("見本の色と幅を渡してください")
        return near_sample(h, s, v, sample, widths)
    raise ValueError("色合いのプリセットではありません")


def mask_from_hsva(raw: bytes, preset: str, sample=None, widths=None) -> bytes:
    """"HSVA float" の並び（h, s, v, a を 4 バイトの小数で）から、選ぶ画素を 255 にした並びを作る。"""
    f = array("f")
    f.frombytes(raw)
    out = bytearray(len(f) // 4)
    for i in range(len(out)):
        j = i * 4
        if f[j + 3] >= ALPHA_MIN / 255 and match_hsv(f[j], f[j + 1], f[j + 2], preset, sample, widths):
            out[i] = 255
    return bytes(out)


def mean_rgb(rgba: bytes, weights: bytes):
    """"R'G'B'A u8" の並びと、同じ数の重み（選択範囲の濃さ 0〜255）から、平均の色（R', G', B'）を出す。
    透明な画素（ALPHA_MIN 未満）は数えない。数える画素がなければ None。"""
    if len(rgba) != 4 * len(weights):
        raise ValueError("画素と重みの数が合いません")
    tr = tg = tb = tw = 0
    for i, w in enumerate(weights):
        j = i * 4
        if w == 0 or rgba[j + 3] < ALPHA_MIN:
            continue
        tr += rgba[j] * w
        tg += rgba[j + 1] * w
        tb += rgba[j + 2] * w
        tw += w
    if tw == 0:
        return None
    return round(tr / tw), round(tg / tw), round(tb / tw)


def hex_text(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def mask_from_luma_alpha(raw: bytes, preset: str) -> bytes:
    """"Y'A u8" の並び（Y', a）から、選ぶ画素を 255 にした並びを作る。"""
    y = raw[0::2].translate(luma_table(preset))
    a = raw[1::2].translate(ALPHA_TABLE)
    n = len(y)
    return (int.from_bytes(y, "little") & int.from_bytes(a, "little")).to_bytes(n, "little")


def ratio_text(selected: int, total: int) -> str:
    if total <= 0:
        return "0%"
    return f"{selected * 100 / total:.1f}%"
