# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-20：色覚シミュレーション（GIMP なしで動く部分）。

- 計算は、sRGB の値を「直線の明るさ（linear RGB）」に戻してから行う。0〜255 のまま掛けない
- 1型（P型）・2型（D型）は Viénot, Brettel & Mollon 1999、3型（T型）は Brettel, Viénot & Mollon 1997
  （libDaltonLens（パブリックドメイン）の、sRGB 用に計算しなおした係数をそのまま使う）
- 強さ（severity）は、元の色とのあいだを直線で混ぜる（libDaltonLens と同じ。異常3色覚の目安）
- 見分けにくくなる色の組は、画像の中で面積の多い色だけで調べる（CIE76 の色差。しきい値はこのツールの決まり）
- シミュレーションは目安。同じ型の人でも見え方は同じではない（T17 の注意として結果の文に毎回書く）
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

RGB = Tuple[int, int, int]

KINDS = {"p": "1型（P型）", "d": "2型（D型）", "t": "3型（T型）"}

# Viénot 1999（linear RGB → linear RGB）。libDaltonLens の dl_vienot_*_rgbCvd_from_rgb
VIENOT = {
    "p": (0.11238, 0.88762, 0.00000,
          0.11238, 0.88762, -0.00000,
          0.00401, -0.00401, 1.00000),
    "d": (0.29275, 0.70725, 0.00000,
          0.29275, 0.70725, -0.00000,
          -0.02234, 0.02234, 1.00000),
}
# Brettel 1997 の 3型（2 枚の面と、どちらの面を使うかを決める向き）。libDaltonLens の brettel_tritan_params
BRETTEL_T = ((1.01277, 0.13548, -0.14826,
              -0.01243, 0.86812, 0.14431,
              0.07589, 0.80500, 0.11911),
             (0.93678, 0.18979, -0.12657,
              0.06154, 0.81526, 0.12320,
              -0.37562, 1.12767, 0.24796),
             (0.03901, -0.02788, -0.01113))

MIN_SEVERITY, MAX_SEVERITY = 0.1, 1.0
MIN_PANEL, MAX_PANEL = 160, 1200
APART = 25.0          # もとは、はっきり違う色（色差 25 以上）
CLOSE = 10.0          # シミュレーションでは近い色（色差 10 未満）
MIN_SHARE = 0.01      # 面積の 1% 以上ある色だけを調べる
MAX_COLORS = 12
MAX_PAIRS = 10
DISCLAIMER = ("シミュレーションは目安です。同じ型の人でも見え方は同じではなく、"
              "画面の色の設定でも変わります。できれば、その型の色覚の人にも見てもらってください")


class CvdError(ValueError):
    pass


def _lin(c8: int) -> float:
    c = c8 / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


_LIN = [_lin(v) for v in range(256)]


def _enc(v: float) -> int:
    if v <= 0.0:
        return 0
    if v >= 1.0:
        return 255
    c = v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return int(c * 255 + 0.5)


def _mul(m, r, g, b):
    return (m[0] * r + m[1] * g + m[2] * b, m[3] * r + m[4] * g + m[5] * b, m[6] * r + m[7] * g + m[8] * b)


def check_kind(kind: str) -> str:
    if kind not in KINDS:
        raise CvdError("色覚の型は p・d・t のどれかです")
    return kind


def check_severity(s: float) -> float:
    if not (MIN_SEVERITY <= s <= MAX_SEVERITY):
        raise CvdError(f"強さは {MIN_SEVERITY}〜{MAX_SEVERITY} です")
    return s


def check_panel(n: int) -> int:
    if not (MIN_PANEL <= n <= MAX_PANEL):
        raise CvdError(f"1 枚の大きさは {MIN_PANEL}〜{MAX_PANEL}px です")
    return n


def simulate(rgb: RGB, kind: str, severity: float = 1.0) -> RGB:
    """sRGB の 1 色を、その型の見え方に近い色にする。"""
    r, g, b = (_LIN[v] for v in rgb)
    if kind == "t":
        m1, m2, n = BRETTEL_T
        m = m1 if r * n[0] + g * n[1] + b * n[2] >= 0 else m2
    else:
        m = VIENOT[kind]
    s = _mul(m, r, g, b)
    if severity < 1.0:
        s = tuple(severity * x + (1 - severity) * y for x, y in zip(s, (r, g, b)))
    return tuple(_enc(x) for x in s)


def simulate_naive(rgb: RGB, kind: str) -> RGB:
    """失敗1の見本：sRGB の値（0〜255）に、そのまま係数を掛けたもの。使ってはいけない。"""
    s = _mul(VIENOT[kind], *rgb)
    return tuple(max(0, min(255, round(x))) for x in s)


def simulate_bytes(data: bytes, kind: str, severity: float = 1.0, bpp: int = 3) -> bytes:
    """RGB（または RGBA。透明の値はそのまま）の並びを、まとめてシミュレーションする。"""
    check_kind(kind)
    check_severity(severity)
    out = bytearray(data)
    cache: Dict[bytes, RGB] = {}
    for i in range(0, len(data), bpp):
        key = data[i:i + 3]
        c = cache.get(key)
        if c is None:
            c = cache[key] = simulate(tuple(key), kind, severity)
        out[i:i + 3] = bytes(c)
    return bytes(out)


def lab(rgb: RGB) -> Tuple[float, float, float]:
    """sRGB（D65）→ CIE L*a*b*。"""
    r, g, b = (_LIN[v] for v in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: RGB, b: RGB) -> float:
    """CIE76 の色差（Lab の距離）。目安。"""
    return math.dist(lab(a), lab(b))


def palette(data: bytes, bpp: int = 3, min_share: float = MIN_SHARE, limit: int = MAX_COLORS):
    """面積の多い色。近い色（各 16 段階）はまとめて平均する。[(色, 割合)] を多い順に。"""
    n = len(data) // bpp
    if n == 0:
        raise CvdError("画像が空です")
    sums: Dict[Tuple[int, int, int], List[int]] = {}
    for i in range(0, len(data), bpp):
        r, g, b = data[i], data[i + 1], data[i + 2]
        s = sums.setdefault((r >> 4, g >> 4, b >> 4), [0, 0, 0, 0])
        s[0] += r
        s[1] += g
        s[2] += b
        s[3] += 1
    found = [((round(s[0] / s[3]), round(s[1] / s[3]), round(s[2] / s[3])), s[3] / n) for s in sums.values()]
    found = [c for c in found if c[1] >= min_share]
    found.sort(key=lambda c: -c[1])
    return found[:limit]


def confusable(colors: Sequence[RGB], kind: str, severity: float = 1.0):
    """もとは違う（APART 以上）のに、シミュレーションでは近い（CLOSE 未満）色の組。近い順に。"""
    sim = {c: simulate(c, kind, severity) for c in colors}
    pairs = []
    for i, a in enumerate(colors):
        for b in colors[i + 1:]:
            d0 = delta_e(a, b)
            d1 = delta_e(sim[a], sim[b])
            if d0 >= APART and d1 < CLOSE:
                pairs.append((a, b, d0, d1))
    pairs.sort(key=lambda p: p[3])
    return pairs[:MAX_PAIRS]


def hex_of(rgb: RGB) -> str:
    return "#%02X%02X%02X" % tuple(rgb)


def pair_line(kind: str, p) -> str:
    a, b, d0, d1 = p
    return f"{KINDS[kind]}：{hex_of(a)} と {hex_of(b)} が近く見えます（色差 {d0:.0f} → {d1:.0f}）"


def fit(w: int, h: int, panel: int) -> Tuple[int, int]:
    """長いほうの辺を panel 以下に縮めた大きさ（広げはしない）。"""
    k = min(1.0, panel / max(w, h))
    return max(1, round(w * k)), max(1, round(h * k))


LABEL_H = 40
GAP = 16


def layout(w: int, h: int, n: int) -> Tuple[int, int, List[Tuple[int, int]]]:
    """2 列に並べる。[(x, y)] は、それぞれの絵の左上（上に見出しの帯がある）。"""
    cols = 2 if n > 1 else 1
    rows = (n + cols - 1) // cols
    cell_w, cell_h = w + GAP, h + LABEL_H + GAP
    pos = [(GAP + (i % cols) * cell_w, GAP + LABEL_H + (i // cols) * cell_h) for i in range(n)]
    return GAP + cols * cell_w, GAP + rows * cell_h, pos


def describe(kinds: Sequence[str], severity: float, size: Tuple[int, int]) -> str:
    names = "・".join(KINDS[k] for k in kinds)
    strength = "2色覚（いちばん強い場合）" if severity >= 1.0 else f"強さ {severity:g}（異常3色覚の目安）"
    return f"色覚シミュレーション：{names}を、{strength}で。1 枚 {size[0]}x{size[1]}px。元の画像は変えていません"
