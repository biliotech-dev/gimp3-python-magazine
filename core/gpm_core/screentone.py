# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-43：スクリーントーン（網点）にする（GIMP なしで動く部分）。

CLIP STUDIO PAINT のトーンの「線数」「角度」の代わりに、GIMP の GEGL の newsprint（新聞印刷）を使う。
- newsprint の period（周期）は px。線数（1 インチあたりの網点の列の数）は、画像の解像度から px に直す（period = dpi ÷ 線数）
- newsprint の最初の値は「線（line）」の 75 度なので、網点にするときは形を決めて渡す
- 灰色の濃さと、網点の黒の割合は同じにならない。同じ設定で灰色の見本を網点にして、黒の割合を数えて見せる
- newsprint の最初の値はなめらかにする（aa-samples 16）ので、点の縁が灰色になる。印刷用には 1（なめらかにしない）にする
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

LPI = (20, 150, 60)                 # 線数：最小・最大・最初の値
ANGLE = (-90.0, 90.0, 45.0)         # 角度：最小・最大・最初の値
SHAPES = {"circle": "丸", "diamond": "ひし形", "line": "線"}
MIN_PERIOD, MAX_PERIOD = 3.0, 200.0  # newsprint の周期（px）。3 より小さいと点にならない。200 は GEGL の上限
PRINT_DPI = 600                     # CLIP STUDIO PAINT の新規作成で、白黒（モノクロ）の原稿が選べるのは 600dpi か 1200dpi
PATCHES = (10, 30, 50, 70, 90)      # 濃さの見本（灰色の %）


class ToneError(ValueError):
    pass


def check_lpi(lpi) -> int:
    if isinstance(lpi, bool) or not isinstance(lpi, int) or not (LPI[0] <= lpi <= LPI[1]):
        raise ToneError(f"線数は {LPI[0]}〜{LPI[1]} の整数です")
    return lpi


def check_angle(a) -> float:
    if isinstance(a, bool) or not isinstance(a, (int, float)) or a != a or not (ANGLE[0] <= a <= ANGLE[1]):
        raise ToneError(f"角度は {ANGLE[0]:g}〜{ANGLE[1]:g} 度です")
    return float(a)


def check_shape(s: str) -> str:
    if s not in SHAPES:
        raise ToneError("網点の形は " + "・".join(SHAPES) + " のどれかです")
    return s


def period(dpi: float, lpi: int) -> float:
    """線数と画像の解像度から、newsprint の周期（px）を出す。小さすぎ・大きすぎは断る。"""
    check_lpi(lpi)
    if not (dpi == dpi) or dpi <= 0:
        raise ToneError("画像の解像度が読めません")
    p = dpi / lpi
    if p < MIN_PERIOD:
        raise ToneError(f"網点が細かすぎます（{dpi:g}dpi で {lpi} 線は {p:.2f}px ごと。{MIN_PERIOD:g}px 以上にしてください）。"
                        f"画像の解像度を上げるか、線数を下げてください")
    if p > MAX_PERIOD:
        raise ToneError(f"網点が大きすぎます（{p:.0f}px ごと。{MAX_PERIOD:g}px まで）")
    return round(p, 3)


def notes(dpi: float, lpi: int) -> List[str]:
    out = []
    if dpi < PRINT_DPI:
        out.append(f"画像の解像度が {dpi:g}dpi です。CLIP STUDIO PAINT の新規作成では、白黒の原稿は {PRINT_DPI}dpi か 1200dpi から選びます。"
                   "入稿先の決まりを確かめてください（解像度だけを変えても、画素は増えません）")
    out.append("網点にしたあとで画像を拡大・縮小すると、モアレ（しま模様）が出ることがあります。大きさを決めてから網点にしてください")
    return out


def check_square(xres: float, yres: float) -> float:
    """横と縦の解像度が同じときだけ、その解像度を返す（ちがうと、網点の周期が横と縦で合わない）。"""
    if abs(xres - yres) > 0.01:
        raise ToneError(f"横と縦の解像度がちがいます（{xres:g}×{yres:g}dpi）。「画像」→「印刷サイズ」などで同じにしてから使ってください")
    return yres


def gray_count(lum: bytes) -> int:
    """Y' u8 の画素のうち、黒（0）でも白（255）でもないものの数。"""
    return sum(1 for v in lum if 0 < v < 255)


def gray_hex(pct: int) -> str:
    """灰色 pct%（0 が白、100 が黒）の sRGB の色。"""
    v = round(255 * (1 - pct / 100))
    return "#%02x%02x%02x" % (v, v, v)


def black_ratio(lum: bytes) -> float:
    """Y' u8 の画素の並びのうち、黒（128 未満）の割合（0〜1）。"""
    return sum(1 for v in lum if v < 128) / len(lum) if lum else 0.0


def table(pairs: Sequence[Tuple[int, float]]) -> str:
    """[(灰色の %, 黒の割合)] → 「灰色 10% → 黒 2%・…」"""
    return "・".join(f"灰色 {g}% → 黒 {round(r * 100)}%" for g, r in pairs)


def layer_name(lpi: int, angle: float, shape: str) -> str:
    return f"トーン（{lpi} 線・{angle:g} 度・{SHAPES[shape]}）"


def settings(dpi: float, lpi: int, angle: float, shape: str) -> Dict:
    """newsprint に渡す設定（白地に黒の 1 色。黒の版は pattern・period・angle）。"""
    return {"color-model": "black-on-white", "pattern": check_shape(shape), "period": period(dpi, lpi),
            "angle": check_angle(angle), "aa-samples": 1}       # なめらかにしない（網点を黒と白だけにする。灰色の縁は印刷でモアレのもと）
