# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-22：名刺・カードの面付け（GIMP なしで動く部分）。

- 1 枚のカードの絵を、A4 などの紙に、すき間なく（または決めたすき間で）何枚も並べる
- 名刺の大きさの最初の値は 91×55mm（日本でよく使われる「4 号」。決まりではなく、事実上の標準）
- 縦長の絵は、横長の枠に入れるとき 90 度回す（のばさない）
- 縦横の比が枠と違うときは、のばさずに収めて、白い余白ができると知らせる
- 内側の余白（最初は 3mm。このツールの目安）より外にかかる文字を知らせる
- 市販の名刺用の台紙は、製品ごとに余白が違う。使う人が説明書の値を入れられるようにする
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .paper import PAPERS, check_dpi, check_mm, px

CARD_MM = (91.0, 55.0)
SHEETS = ("a4", "b5", "a3")
DPIS = (300, 350)
MIN_IMAGE_DPI = 300          # これより粗いと知らせる（このツールの目安）
SAFE_MM = 3.0                # 内側の余白の最初の値（このツールの目安）
MAX_CARDS = 100
ASPECT_TOL = 0.02            # 縦横の比のずれが 2% までなら、同じとみなす
MARK_MM = 5.0                # トンボ（切る位置のしるし）の長さ
MARK_GAP_MM = 1.0            # カードとトンボのすき間
SCALE_MM = 50.0              # 「100% で印刷したか」を確かめる線の長さ


class ImpositionError(ValueError):
    pass


@dataclass(frozen=True)
class Slot:
    x: float          # 紙の左上からの位置（mm）
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Plan:
    sheet: Tuple[float, float]       # 紙の幅・高さ（mm）
    card: Tuple[float, float]        # カードの幅・高さ（mm）
    cols: int
    rows: int
    gap: Tuple[float, float]
    left: float                      # カードを並べた範囲の左上（mm）
    top: float
    slots: Tuple[Slot, ...]
    printer_margin: float

    @property
    def count(self) -> int:
        return self.cols * self.rows

    @property
    def right(self) -> float:
        return self.sheet[0] - self.left - self.cols * self.card[0] - (self.cols - 1) * self.gap[0]

    @property
    def bottom(self) -> float:
        return self.sheet[1] - self.top - self.rows * self.card[1] - (self.rows - 1) * self.gap[1]


def sheet_mm(key: str) -> Tuple[float, float]:
    if key not in SHEETS:
        raise ImpositionError("紙は A4・B5・A3 のどれかです")
    _label, w, h = PAPERS[key]
    return w, h


def fit(length: float, card: float, gap: float, margin: float) -> int:
    """長さ length の中に、両はしに margin を残して、card を gap おきに何枚並べられるか。"""
    usable = length - 2 * margin
    return 0 if usable < card else int((usable + gap) // (card + gap) + 1e-9)


def make_plan(sheet: str = "a4", card_w: float = CARD_MM[0], card_h: float = CARD_MM[1],
              gap_x: float = 0.0, gap_y: float = 0.0, printer_margin: float = 5.0,
              left: Optional[float] = None, top: Optional[float] = None,
              cols: Optional[int] = None, rows: Optional[int] = None) -> Plan:
    """並べ方を決める。left・top を入れなければ、紙の真ん中に寄せる。cols・rows を入れなければ、入るだけ並べる。"""
    W, H = sheet_mm(sheet)
    check_mm("カードの幅", card_w, 20, 200)
    check_mm("カードの高さ", card_h, 20, 200)
    check_mm("横のすき間", gap_x, 0, 20)
    check_mm("縦のすき間", gap_y, 0, 20)
    check_mm("プリンターの余白", printer_margin, 0, 20)
    nc = cols if cols else fit(W, card_w, gap_x, printer_margin)
    nr = rows if rows else fit(H, card_h, gap_y, printer_margin)
    if nc < 1 or nr < 1:
        raise ImpositionError("この紙には、カードが 1 枚も入りません")
    if nc * nr > MAX_CARDS:
        raise ImpositionError(f"1 枚の紙に並べるのは {MAX_CARDS} 枚までです")
    used_w = nc * card_w + (nc - 1) * gap_x
    used_h = nr * card_h + (nr - 1) * gap_y
    lx = (W - used_w) / 2 if left is None else check_mm("左の余白", left, 0, W)
    ty = (H - used_h) / 2 if top is None else check_mm("上の余白", top, 0, H)
    if lx + used_w > W + 1e-6 or ty + used_h > H + 1e-6:
        raise ImpositionError("カードが紙からはみ出します。枚数か余白を見直してください")
    slots = tuple(Slot(lx + c * (card_w + gap_x), ty + r * (card_h + gap_y), card_w, card_h)
                  for r in range(nr) for c in range(nc))
    return Plan((W, H), (card_w, card_h), nc, nr, (gap_x, gap_y), lx, ty, slots, printer_margin)


def plan_naive(sheet: str = "a4", card_w: float = CARD_MM[0], card_h: float = CARD_MM[1]) -> Plan:
    """失敗の見本：紙の左上の角から、すき間なく入るだけ並べる（使わない）。"""
    W, H = sheet_mm(sheet)
    nc, nr = int(W // card_w), int(H // card_h)
    slots = tuple(Slot(c * card_w, r * card_h, card_w, card_h) for r in range(nr) for c in range(nc))
    return Plan((W, H), (card_w, card_h), nc, nr, (0.0, 0.0), 0.0, 0.0, slots, 0.0)


def in_printer_margin(plan: Plan) -> List[int]:
    """プリンターの余白（刷れないかもしれないところ）にかかるカードの番号（1 から）。"""
    m, (W, H) = plan.printer_margin, plan.sheet
    return [i + 1 for i, s in enumerate(plan.slots)
            if s.x < m - 1e-6 or s.y < m - 1e-6 or s.x + s.w > W - m + 1e-6 or s.y + s.h > H - m + 1e-6]


def portrait(w: float, h: float) -> bool:
    return h > w


def needs_rotation(img_w: int, img_h: int, card_w: float, card_h: float) -> bool:
    """絵と枠の、縦長・横長が逆なら True（90 度回して入れる）。"""
    return portrait(img_w, img_h) != portrait(card_w, card_h) and img_w != img_h


def placed(img_w: int, img_h: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    """のばさずに枠に収めたときの (x, y, w, h)（枠の中の位置）。"""
    if img_w <= 0 or img_h <= 0:
        raise ImpositionError("絵の大きさが 0 です")
    k = min(box_w / img_w, box_h / img_h)
    w, h = max(1, round(img_w * k)), max(1, round(img_h * k))
    return (box_w - w) // 2, (box_h - h) // 2, w, h


def stretch_naive(img_w: int, img_h: int, box_w: int, box_h: int) -> Tuple[float, float]:
    """失敗の見本：枠いっぱいにのばしたときの、横と縦の倍率（使わない）。"""
    return box_w / img_w, box_h / img_h


def aspect_off(img_w: int, img_h: int, card_w: float, card_h: float) -> float:
    """絵と枠の、縦横の比のずれ（0 なら同じ）。回したあとの絵で呼ぶ。"""
    return abs((img_w / img_h) / (card_w / card_h) - 1)


def image_dpi(img_w: int, img_h: int, card_w: float, card_h: float) -> float:
    """絵を枠に収めたときの、紙の上での細かさ（dpi）。回したあとの絵で呼ぶ。"""
    return min(img_w / (card_w / 25.4), img_h / (card_h / 25.4))


def outside_safe(box: Tuple[int, int, int, int], img_w: int, img_h: int, card_w: float, card_h: float,
                 safe_mm: float = SAFE_MM) -> Optional[float]:
    """絵の中の四角 box（px）が、カードのふちから safe_mm より内側に収まっていなければ、ふちまでの mm を返す。

    回す前の絵の向きで呼ぶ（card_w・card_h も絵の向きに合わせる）。
    """
    check_mm("内側の余白", safe_mm, 0, 10)
    x, y, w, h = box
    kx, ky = card_w / img_w, card_h / img_h
    d = min(x * kx, y * ky, (img_w - x - w) * kx, (img_h - y - h) * ky)
    return None if d >= safe_mm - 1e-9 else max(0.0, d)


def marks(plan: Plan) -> List[Tuple[float, float, float, float]]:
    """トンボ（切る位置のしるし）の線。(x0, y0, x1, y1) mm。紙のふちとカードの間に引く。"""
    W, H = plan.sheet
    xs = sorted({round(s.x, 3) for s in plan.slots} | {round(s.x + s.w, 3) for s in plan.slots})
    ys = sorted({round(s.y, 3) for s in plan.slots} | {round(s.y + s.h, 3) for s in plan.slots})
    top, bottom = plan.top, plan.sheet[1] - plan.bottom
    left, right = plan.left, plan.sheet[0] - plan.right
    out = []
    for x in xs:
        if top - MARK_GAP_MM - MARK_MM >= 0:
            out.append((x, top - MARK_GAP_MM - MARK_MM, x, top - MARK_GAP_MM))
        if bottom + MARK_GAP_MM + MARK_MM <= H:
            out.append((x, bottom + MARK_GAP_MM, x, bottom + MARK_GAP_MM + MARK_MM))
    for y in ys:
        if left - MARK_GAP_MM - MARK_MM >= 0:
            out.append((left - MARK_GAP_MM - MARK_MM, y, left - MARK_GAP_MM, y))
        if right + MARK_GAP_MM + MARK_MM <= W:
            out.append((right + MARK_GAP_MM, y, right + MARK_GAP_MM + MARK_MM, y))
    return out


def scale_bar(plan: Plan) -> Optional[Tuple[float, float, float]]:
    """下の余白に置く 50mm の線 (x, y, 長さ) mm。トンボと重ならない、カードの切れ目の間に置く。

    下の余白が 4mm より狭いか、50mm＋すき間の入る切れ目の間がなければ、置かない（None）。
    """
    if plan.bottom < 4.0:
        return None
    xs = sorted({round(s.x, 3) for s in plan.slots} | {round(s.x + s.w, 3) for s in plan.slots})
    for a, b in zip(xs, xs[1:]):
        if b - a >= SCALE_MM + 6:
            return (a + b - SCALE_MM) / 2, plan.sheet[1] - plan.bottom / 2, SCALE_MM
    return None


def page_px(plan: Plan, dpi: int) -> Tuple[int, int]:
    check_dpi(dpi)
    return px(plan.sheet[0], dpi), px(plan.sheet[1], dpi)


def slot_px(slot: Slot, dpi: int) -> Tuple[int, int, int, int]:
    """カードの枠の px。となりの枠とすき間なく接するよう、はしを丸めてから幅を出す。"""
    x0, y0 = round(slot.x * dpi / 25.4), round(slot.y * dpi / 25.4)
    x1, y1 = round((slot.x + slot.w) * dpi / 25.4), round((slot.y + slot.h) * dpi / 25.4)
    return x0, y0, x1 - x0, y1 - y0


def pdf_page_mm(media_box: Sequence[float]) -> Tuple[float, float]:
    """PDF の MediaBox（pt）を mm にする。1pt = 1/72 インチ。"""
    x0, y0, x1, y1 = media_box
    return round((x1 - x0) * 25.4 / 72, 1), round((y1 - y0) * 25.4 / 72, 1)


def describe(plan: Plan) -> str:
    W, H = plan.sheet
    return (f"{W:g}×{H:g}mm の紙に {plan.card[0]:g}×{plan.card[1]:g}mm を {plan.cols}×{plan.rows}＝{plan.count} 面"
            f"（余白 左 {plan.left:.1f}・右 {plan.right:.1f}・上 {plan.top:.1f}・下 {plan.bottom:.1f}mm）")


NOTE_PRINT = "印刷するときは、拡大・縮小なし（100%・実際のサイズ）にしてください。下の線が 50mm なら、合っています"
NOTE_NO_BAR = "50mm の線を置く場所がありませんでした。カードの大きさを定規で測って、100% で印刷できたか確かめてください"
NOTE_SHEET = "市販の名刺用の台紙は、製品ごとに余白が違います。説明書の値を「左の余白」「上の余白」に入れてください"
