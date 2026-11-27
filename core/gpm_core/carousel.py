# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""Instagram のカルーセル（複数枚の投稿）に、横長の 1 枚を分けて入れるための計算（core.export・core.layout）。
標準ライブラリだけで動く。ステップ2-13 で使う。

考え方
- 全部のスライドを同じ形（4:5・1:1・3:4）にする。Instagram は、1 枚めの形を投稿全体に使うため
- 横長の画像を「スライドの幅 × 枚数」の帯に合わせてから、等分に切る。切れ目にすき間も重なりもない
- 枚数は 2〜20（Instagram のヘルプと、公式の API の説明。2026-11-17 に確認）
- 帯に合わせるとき、真ん中を切る（最初の値）か、余白を足す。切るときは、元の画像で何 px 切れるかを見せる
- 選択範囲（顔や文字など、切れてほしくないところ）を切れ目がまたぐときは知らせる
- 書き出す名前は「名前-01.jpg」から。どれか 1 つでも同じ名前があれば、全部の名前に「-2」などをつける
  （1 枚だけ「(2)」がつくと、並べたときの順番がくずれるため）
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from .paper import contain_size, cover_size
from .safety import safe_filename

RATIOS = {"4x5": (1080, 1350, "4:5（1080x1350）"), "1x1": (1080, 1080, "1:1（1080x1080）"),
          "3x4": (1080, 1440, "3:4（1080x1440）")}
FITS = ("crop", "pad")
FIT_NAMES = {"crop": "真ん中を切る", "pad": "余白を足す（切らない）"}
MIN_SLIDES = 2
MAX_SLIDES = 20             # 1 つの投稿に入れられる数（アプリも公式の API も 20。2026-11-17 に確認）
MAX_SIDE = 12000            # 元の画像の縦横の上限
CUT_WARN = 0.25             # 元の画像の、これだけの割合が切れるなら知らせる


class CarouselError(ValueError):
    """設定が決まりに合わないときのエラー。"""


@dataclass
class Plan:
    count: int
    slide_w: int
    slide_h: int
    w: int                  # 帯に合わせたあとの画像の大きさ
    h: int
    x: int                  # 帯の中での位置（切るときは負になる）
    y: int
    scale: float            # 元の 1px が、帯で何 px か
    cut_x: int              # 切れる幅（元の画像の px。左右それぞれ）
    cut_y: int
    fit: str
    ratio: str


def check_count(n) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or not (n == 0 or MIN_SLIDES <= n <= MAX_SLIDES):
        raise CarouselError(f"枚数は 0（自動）か、{MIN_SLIDES}〜{MAX_SLIDES} です")
    return n


def auto_count(src_w: int, src_h: int, ratio: str = "4x5") -> int:
    """切れる幅がいちばん少なくなる枚数（2〜20）。"""
    sw, sh, _ = RATIOS[ratio]
    n = round((src_w / src_h) / (sw / sh))
    return max(MIN_SLIDES, min(MAX_SLIDES, n))


def make_plan(src_w: int, src_h: int, ratio: str = "4x5", count: int = 0, fit: str = "crop") -> Plan:
    if ratio not in RATIOS:
        raise CarouselError("スライドの形が正しくありません")
    if fit not in FITS:
        raise CarouselError("合わせ方が正しくありません")
    if not (1 <= src_w <= MAX_SIDE and 1 <= src_h <= MAX_SIDE):
        raise CarouselError(f"元の画像の縦横は {MAX_SIDE}px までです")
    n = check_count(count) or auto_count(src_w, src_h, ratio)
    sw, sh, _ = RATIOS[ratio]
    if fit == "crop":
        w, h, x, y = cover_size(src_w, src_h, n * sw, sh)
    else:
        w, h, x, y = contain_size(src_w, src_h, n * sw, sh)
    k = w / src_w
    cut_x = math.ceil(-x / k) if x < 0 else 0
    cut_y = math.ceil(-y / k) if y < 0 else 0
    return Plan(n, sw, sh, w, h, x, y, k, cut_x, cut_y, fit, ratio)


def seams(p: Plan) -> List[float]:
    """切れ目の位置（元の画像の x。px）。1 枚めと 2 枚めの間から順に。"""
    return [(i * p.slide_w - p.x) / p.scale for i in range(1, p.count)]


def seam_hits(p: Plan, box: Optional[Tuple[int, int, int, int]]) -> List[int]:
    """選択範囲 (x, y, w, h)（元の画像の px）を切れ目がまたぐとき、その切れ目の番号（1 から）。"""
    if not box:
        return []
    x0, x1 = box[0], box[0] + box[2]
    return [i for i, s in enumerate(seams(p), 1) if x0 < s < x1]


def notes(p: Plan, hits: Iterable[int] = ()) -> List[str]:
    out = []
    hits = list(hits)
    if hits:
        where = "・".join(f"{i} 枚めと {i + 1} 枚めの間" for i in hits)
        out.append(f"選択範囲を、切れ目（{where}）がまたいでいます。顔や文字が分かれていないか、確かめてください")
    lost = 1 - (1 - 2 * p.cut_x / max(1, p.w / p.scale)) * (1 - 2 * p.cut_y / max(1, p.h / p.scale))
    if lost >= CUT_WARN:
        out.append(f"元の画像の約 {lost * 100:.0f}% が切れます。枚数を変えるか、「余白を足す」にしてください")
    if p.scale > 1.0 + 1e-9:
        out.append(f"元の画像を {p.scale:.2f} 倍に広げています。ぼやけて見えることがあります")
    return out


def describe(p: Plan) -> str:
    text = f"{p.count} 枚・{RATIOS[p.ratio][2]}・{FIT_NAMES[p.fit]}"
    if p.cut_x or p.cut_y:
        text += f"（元の画像の左右 {p.cut_x}px・上下 {p.cut_y}px ずつが切れる）"
    elif p.fit == "pad" and (p.x or p.y):
        text += f"（余白：左右 {p.x}px・上下 {p.y}px ずつ）"
    return text


def slide_names(stem: str, count: int, existing: Iterable[str] = ()) -> List[str]:
    """「名前-01.jpg」…。どれか 1 つでも existing にあれば、全部に「-2」「-3」…をつける。"""
    stem = safe_filename(stem, default="carousel")[:60]
    taken = {e.casefold() for e in existing}
    for k in range(1, 100):
        tail = "" if k == 1 else f"-{k}"
        names = [f"{stem}{tail}-{i:02d}.jpg" for i in range(1, count + 1)]
        if not any(n.casefold() in taken for n in names):
            return names
    raise CarouselError("書き出す名前を決められませんでした")


def check_color(s) -> str:
    from .text import check_color as _c
    try:
        return _c(s)
    except ValueError:
        raise CarouselError("余白の色は #RRGGBB の形（例：#FFFFFF）で書いてください") from None
