# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-19：文字と背景のコントラスト比（WCAG 2.2 の式。GIMP なしで動く部分）。

- 相対輝度とコントラスト比は、WCAG 2.2 の定義の式のまま（sRGB、しきい値 0.04045）
- 比は丸めずに、しきい値（4.5・3・7）とくらべる。表示は小数第 2 位で「切り捨て」（4.499 を 4.5 と見せない）
- 大きい文字（18pt 以上、太字なら 14pt 以上）は、画面に表示したときの CSS px で決める（1pt = 4/3px）
- 背景が一色でないときは、文字の下の背景の画素ごとに比を出し、いちばん悪い値で判定する（WCAG の F83 の確かめ方：
  白い文字はいちばん明るいところ、黒い文字はいちばん暗いところ）。悪いほうの 1% を除いた値は、参考として並べるだけ
- 計算の合格は、読みやすさの保証ではない（T17）。結果の文に毎回書く
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

LEVELS = {"AA": (4.5, 3.0), "AAA": (7.0, 4.5)}     # （ふつうの文字, 大きい文字）
LARGE_PX = 18 * 4 / 3                              # 18pt = 24px
LARGE_BOLD_PX = 14 * 4 / 3                         # 14pt = 18.67px
WORST_SHARE = 0.01                                 # 参考の値で、悪いほうから除く割合（判定には使わない）
MAX_TEXTS = 50
_BOLD = re.compile(r"bold|black|heavy|extrabold|semibold|demibold|w[6-9]\b", re.I)
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
DISCLAIMER = "計算上の比です。合格でも、読みやすいとは限りません（細い字・模様のある背景・画面の設定で変わります）"

RGB = Tuple[int, int, int]


class ContrastError(ValueError):
    pass


def _lin(c8: int) -> float:
    c = c8 / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb: RGB) -> float:
    r, g, b = (_lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: RGB, b: RGB) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def shown(r: float) -> str:
    """表示用。小数第 2 位で切り捨て（4.499 → 4.49）。比べるときは、この文字ではなく r を使う。"""
    return f"{math.floor(r * 100 + 1e-9) / 100:.2f}"


def css_px(size_px: float, image_w: int, show_w: int = 0) -> float:
    """画像の中の文字の大きさ（px）を、画面に表示したときの CSS px にする。show_w が 0 なら等倍。"""
    if show_w < 0:
        raise ContrastError("表示する幅は 0 以上にしてください")
    return size_px if not show_w else size_px * show_w / image_w


def is_bold(font_name: str) -> bool:
    return bool(_BOLD.search(font_name or ""))


def is_large(px: float, bold: bool) -> bool:
    return px >= LARGE_PX or (bold and px >= LARGE_BOLD_PX)


def need(level: str, large: bool) -> float:
    if level not in LEVELS:
        raise ContrastError("レベルは AA か AAA です")
    return LEVELS[level][1 if large else 0]


def _counts(bg) -> List[Tuple[RGB, int]]:
    """画素の並び（[色, ...]）か、色ごとの数（{色: 数}）を、[(色, 数)] にそろえる。"""
    if hasattr(bg, "items"):
        return [(tuple(c), n) for c, n in bg.items() if n > 0]
    found = {}
    for c in bg:
        c = tuple(c)
        found[c] = found.get(c, 0) + 1
    return list(found.items())


def worst(fg: RGB, bg) -> Tuple[float, float]:
    """背景の画素ごとの比のうち、悪いほうの 1% を除いた次の値（参考）と、いちばん悪い値（判定に使う）。

    bg は画素の並びか、色ごとの数。いちばん悪い値は、間引かずに全部の色から出す（F83 の確かめ方）。
    """
    counts = sorted((ratio(fg, c), n) for c, n in _counts(bg))
    if not counts:
        raise ContrastError("文字の下に背景がありません")
    total = sum(n for _r, n in counts)
    skip = min(total - 1, int(total * WORST_SHARE))
    seen = 0
    for r, n in counts:
        seen += n
        if seen > skip:
            return r, counts[0][0]
    return counts[-1][0], counts[0][0]


def mean_color(bg) -> RGB:
    counts = _counts(bg)
    total = sum(n for _c, n in counts)
    return tuple(round(sum(c[k] * n for c, n in counts) / total) for k in range(3))


def check_color(s, label: str) -> RGB:
    s = (s or "").strip()
    if not _COLOR.fullmatch(s):
        raise ContrastError(f"{label}は #RRGGBB の形で書いてください")
    return tuple(int(s[k:k + 2], 16) for k in (1, 3, 5))


def hex_of(rgb: RGB) -> str:
    return "#%02X%02X%02X" % rgb


@dataclass(frozen=True)
class Result:
    name: str
    fg: RGB
    r: float               # 判定に使う比（いちばん悪い値。F83）
    r_ex: float            # 悪いほうの 1% を除いた比（参考。判定には使わない）
    r_mean: float          # 背景の平均の色との比（参考。判定には使わない）
    px: float              # 画面での CSS px
    bold: bool
    large: bool
    need: float
    ok: bool
    note: str = ""


def judge(name: str, fg: RGB, bg, px: float, bold: bool, level: str = "AA",
          note: str = "") -> Result:
    r_ex, r = worst(fg, bg)
    large = is_large(px, bold)
    n = need(level, large)
    return Result(name, fg, r, r_ex, ratio(fg, mean_color(bg)), px, bold, large, n, r >= n and not note, note)


def line(res: Result, level: str = "AA") -> str:
    size = "大きい文字" if res.large else "ふつうの文字"
    head = "○ 合格" if res.ok else ("△ 要確認" if res.note else "× 不足")
    text = (f"{head}：「{res.name}」 {shown(res.r)}:1（{level}・{size}は {res.need:g}:1 以上）"
            f" 文字 {hex_of(res.fg)}・画面で {res.px:.1f}px{'・太字' if res.bold else ''}")
    if shown(res.r_ex) != shown(res.r):
        text += f"（参考：悪いほうの 1% を除くと {shown(res.r_ex)}:1）"
    return text + (f"。{res.note}" if res.note else "")


def notes(results: Sequence[Result]) -> List[str]:
    found = []
    for res in results:
        if not res.note and res.r_mean >= res.need > res.r:
            found.append(f"「{res.name}」は、背景の平均の色となら {shown(res.r_mean)}:1 ですが、"
                         f"文字の下のいちばん明るい（暗い）ところでは {shown(res.r)}:1 です。背景に模様やグラデーションがあります")
    return found


def layer_note(opacity: float, normal_mode: bool) -> str:
    """不透明度やモードが変わっていると、文字の色が見た目と違う。判定はせずに知らせる。"""
    parts = []
    if opacity < 100:
        parts.append(f"不透明度 {opacity:g}%")
    if not normal_mode:
        parts.append("レイヤーモードがノーマルでない")
    return ("、".join(parts) + " のため、文字の色が見た目と違います。判定していません") if parts else ""


def name_of(text: str, limit: int = 20) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[:limit] + "…"


def summary(results: Sequence[Result]) -> str:
    ok = sum(1 for r in results if r.ok)
    bad = sum(1 for r in results if not r.ok and not r.note)
    hold = sum(1 for r in results if r.note)
    return f"コントラスト比：文字のレイヤー {len(results)} 個（合格 {ok}・不足 {bad}・要確認 {hold}）"


def csv_rows(results: Sequence[Result], level: str) -> List[List[str]]:
    rows = [["文字", "文字の色", "比（いちばん悪い・判定）", "悪いほうの1%を除いた比（参考）", "背景の平均との比", "画面でのpx", "太字",
             "大きい文字", "必要な比", "結果", "メモ"]]
    for r in results:
        rows.append([r.name, hex_of(r.fg), shown(r.r), shown(r.r_ex), shown(r.r_mean), f"{r.px:.1f}",
                     "はい" if r.bold else "いいえ", "はい" if r.large else "いいえ", f"{r.need:g}",
                     "合格" if r.ok else ("要確認" if r.note else "不足"), r.note])
    return rows
