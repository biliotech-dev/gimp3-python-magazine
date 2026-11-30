# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-23：チラシの価格表示の整形（GIMP なしで動く部分）。

- 税込価格は、整数（Fraction）で計算する。小数（float）で 1.1 を掛けない
- 端数の処理は、切り捨て・四捨五入・切り上げから選ぶ（国税庁の通達：どれでもよい）
- 四捨五入は「0.5 は切り上げ」。Python の round()（0.5 は偶数へ）は使わない
- 表示の型は、国税庁が総額表示として示す例から選ぶ
- 文字は Pango のマークアップで 1 つのテキストレイヤーにし、数字・円・（税込）の大きさの比をそろえる。
  使う人の入れた文字は、必ず html.escape してからマークアップに入れる
"""
from __future__ import annotations

import html
import math
from dataclasses import dataclass
from fractions import Fraction
from typing import List, Optional

MAX_PRICE = 99_999_999
MAX_RATE = 30
ROUNDINGS = ("floor", "round", "ceil")
ROUNDING_NAMES = {"floor": "切り捨て", "round": "四捨五入", "ceil": "切り上げ"}
STYLES = ("komi", "nuki", "uchi", "nuki-main")
MAX_LABEL = 20


class PriceError(ValueError):
    pass


def check_price(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_PRICE:
        raise PriceError(f"価格は 0〜{MAX_PRICE:,} 円の整数にしてください")
    return v


def check_rate(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_RATE:
        raise PriceError(f"税率は 0〜{MAX_RATE} % の整数にしてください")
    return v


def round_yen(x: Fraction, how: str) -> int:
    """円未満の端数を処理する。x は分数（正の数）。"""
    if how == "floor":
        return math.floor(x)
    if how == "ceil":
        return math.ceil(x)
    if how == "round":
        return math.floor(x + Fraction(1, 2))         # 0.5 は切り上げ（四捨五入）
    raise PriceError("端数の処理は、切り捨て・四捨五入・切り上げのどれかです")


def with_tax(base: int, rate: int, how: str = "floor") -> int:
    """税抜価格から税込価格。"""
    return round_yen(Fraction(check_price(base) * (100 + check_rate(rate)), 100), how)


def with_tax_naive(base: int, rate: int, how: str = "floor") -> int:
    """失敗の見本：小数で掛けて、Python の round() を使う（使わない）。"""
    x = base * (1 + rate / 100)
    return {"floor": math.floor, "ceil": math.ceil, "round": round}[how](x)


def base_of(total: int, rate: int, how: str = "floor") -> int:
    """税込価格から、税抜価格の目安（端数は how で処理）。"""
    return round_yen(Fraction(check_price(total) * 100, 100 + check_rate(rate)), how)


@dataclass(frozen=True)
class Price:
    total: int        # 税込価格（表示の主役）
    base: int         # 税抜価格
    tax: int          # 消費税額等（total - base）
    rate: int
    from_total: bool  # 税込価格を入れたか
    exact: bool       # base が割り切れたか（税込から出したとき）


def make_price(value: int, rate: int, entered: str = "base", how: str = "floor") -> Price:
    """entered="base" なら税抜価格、"total" なら税込価格を入れた。税込を入れたときは、その値を変えない。"""
    check_price(value)
    check_rate(rate)
    if entered == "base":
        total = with_tax(value, rate, how)
        return Price(total, value, total - value, rate, False, True)
    if entered == "total":
        base = base_of(value, rate, how)
        exact = Fraction(value * 100, 100 + rate).denominator == 1
        return Price(value, base, value - base, rate, True, exact)
    raise PriceError("入れた価格は、税抜か税込のどちらかです")


def yen(n: int) -> str:
    return f"{n:,}"


def check_label(s: str) -> str:
    s = s or ""
    if len(s) > MAX_LABEL or any(c in s for c in "\r\n\t") or any(ord(c) < 32 for c in s):
        raise PriceError(f"前につける文字は 1 行・{MAX_LABEL} 文字までです")
    return s


def check_ratio(name: str, v: float) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not 0.2 <= v <= 1.0:
        raise PriceError(f"{name}の大きさの比は 0.2〜1.0 です")
    return float(v)


def plain(p: Price, style: str = "komi", label: str = "") -> str:
    """表示の文字（マークアップなし）。"""
    head = f"{label} " if label else ""
    if style == "komi":
        return f"{head}{yen(p.total)}円（税込）"
    if style == "nuki":
        return f"{head}{yen(p.total)}円（税抜価格{yen(p.base)}円）"
    if style == "uchi":
        return f"{head}{yen(p.total)}円（うち消費税額等{yen(p.tax)}円）"
    if style == "nuki-main":
        return f"{head}{yen(p.base)}円（税込価格{yen(p.total)}円）"
    raise PriceError("表示の型が正しくありません")


def _span(text: str, size_px: float, dpi: float) -> str:
    # Pango の size は 1/1024 ポイント単位。GIMP は画像の解像度で pt を px にする（失敗3のあとで分かったこと）
    return f'<span size="{round(size_px * 72 / dpi * 1024)}">{html.escape(text, quote=True)}</span>'


def markup(p: Price, style: str = "komi", label: str = "", size_px: float = 120.0,
           yen_ratio: float = 0.5, note_ratio: float = 0.35, dpi: float = 72.0) -> str:
    """数字は size_px、「円」は yen_ratio 倍、かっこの中は note_ratio 倍。1 行のマークアップ。"""
    check_label(label)
    check_ratio("円", yen_ratio)
    check_ratio("かっこの中", note_ratio)
    if not 8 <= size_px <= 1000:
        raise PriceError("数字の大きさは 8〜1000px です")
    if not 1 <= dpi <= 10000:
        raise PriceError("画像の解像度が正しくありません")
    main = p.base if style == "nuki-main" else p.total
    note = plain(p, style).split("（", 1)[1]
    parts = []
    if label:
        parts.append(_span(label + " ", size_px * note_ratio, dpi))
    parts += [_span(yen(main), size_px, dpi), _span("円", size_px * yen_ratio, dpi),
              _span("（" + note, size_px * note_ratio, dpi)]
    return "<markup>" + "".join(parts) + "</markup>"


def notes(p: Price, style: str, how: str, note_ratio: float) -> List[str]:
    out = []
    if p.from_total and not p.exact and style in ("nuki", "uchi", "nuki-main"):
        out.append(f"税抜価格 {yen(p.base)}円は、{yen(p.total)}円 ÷ {100 + p.rate}/100 の端数を"
                   f"{ROUNDING_NAMES[how]}にした目安です（割り切れません）。もう一度税込にすると "
                   f"{yen(with_tax(p.base, p.rate, how))}円 になります")
    if style == "nuki-main":
        out.append("税抜価格を大きく出す型です。税抜価格をことさら強調して、税込価格とまちがえさせる表示は、"
                   "総額表示に当たらないことがあります。かっこの中の税込価格も、はっきり読める大きさにしてください")
        if note_ratio < 0.5:
            out.append(f"かっこの中（税込価格）が、数字の {note_ratio:g} 倍の大きさです。0.5 倍以上をおすすめします（このツールの目安）")
    return out


def describe(p: Price, how: str) -> str:
    src = "税込価格" if p.from_total else "税抜価格"
    return (f"{src} {yen(p.total if p.from_total else p.base)}円・税率 {p.rate}%・端数は{ROUNDING_NAMES[how]} → "
            f"税込 {yen(p.total)}円（税抜 {yen(p.base)}円・消費税額等 {yen(p.tax)}円）")


DISCLAIMER = ("税率と表示のしかたは、売るものと時期で変わります。値札やチラシに出す前に、"
              "国税庁などの最新の案内で確かめてください")


def re_color(s: str) -> bool:
    return len(s) == 7 and s[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in s[1:])
