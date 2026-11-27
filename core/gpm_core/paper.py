# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""紙の大きさと、印刷する線の位置の計算（core.layout）。標準ライブラリだけで動く。

ステップ1-13（プリント素材）と1-14（はがき）で使う。
GIMP を呼ぶ前に、ここで「どこに、何 px の四角を塗るか」だけを決める。

- 長さは mm で受け取り、px には最後に1回だけ直す（1マスずつ丸めて足すと、誤差がたまる）
- 線は「細長い四角」として返す。GIMP では、選択範囲に足してから一度に塗る
- 作る前に、画像の大きさの上限を確かめる（T03）
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .safety import check_image_size

MM_PER_INCH = 25.4
MIN_DPI, MAX_DPI = 150, 600
# 用紙の大きさ（mm、縦向きの幅×高さ）。A 列は ISO 216、B 列は日本の JIS の B 列
# （JIS B5 は 182×257mm。ISO の B5 176×250mm とは違う）。
# はがきは、日本郵便が発行する通常はがきの大きさ（長辺 14.8cm・短辺 10cm。内国郵便約款 第21条）。
PAPERS: Dict[str, Tuple[str, float, float]] = {
    "a4": ("A4", 210.0, 297.0),
    "b5": ("B5", 182.0, 257.0),
    "a3": ("A3", 297.0, 420.0),
    "b4": ("B4", 257.0, 364.0),
    "hagaki": ("はがき", 100.0, 148.0),
}
MAX_ITEMS = 20000                       # 1枚に塗る四角の数の上限（細かすぎる指定を止める）
GENKOU_ROWS, GENKOU_COLS = 20, 20       # 原稿用紙：1行20字 × 20行（400字）
GENKOU_GAP = 0.25                       # 行と行のすき間（マスの幅に対する割合）
GENKOU_CENTER = 1.5                     # 真ん中の柱の幅（マスの幅に対する割合）


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


def check_dpi(dpi: int) -> int:
    if isinstance(dpi, bool) or not isinstance(dpi, int) or not MIN_DPI <= dpi <= MAX_DPI:
        raise ValueError(f"解像度は {MIN_DPI}〜{MAX_DPI} dpi の整数にしてください")
    return dpi


def check_mm(name: str, v: float, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name}は {lo:g}〜{hi:g}mm にしてください")
    return float(v)


def mm_to_px(mm: float, dpi: int) -> float:
    return mm * dpi / MM_PER_INCH


def px(mm: float, dpi: int) -> int:
    return int(round(mm_to_px(mm, dpi)))


def line_px(thickness_mm: float, dpi: int) -> int:
    """線の太さ（px）。どんなに細くても 1px。"""
    return max(1, px(thickness_mm, dpi))


def paper_mm(key: str, landscape: bool = False) -> Tuple[float, float]:
    if key not in PAPERS:
        raise ValueError(f"知らない用紙です: {str(key)[:20]}")
    _, w, h = PAPERS[key]
    return (h, w) if landscape else (w, h)


def paper_px(key: str, landscape: bool, dpi: int) -> Tuple[int, int]:
    w_mm, h_mm = paper_mm(key, landscape)
    w, h = px(w_mm, check_dpi(dpi)), px(h_mm, dpi)
    check_image_size(w, h)
    return w, h


def positions(start_mm: float, step_mm: float, count: int, dpi: int) -> List[int]:
    """start_mm から step_mm おきに count 本ぶんの位置（px）。毎回 mm から直す。"""
    return [px(start_mm + i * step_mm, dpi) for i in range(count)]


def fit_count(length_mm: float, step_mm: float) -> int:
    """length_mm に、step_mm のマスがいくつ入るか。"""
    if step_mm <= 0:
        raise ValueError("マスの大きさは0より大きくしてください")
    return int(math.floor(length_mm / step_mm + 1e-9))


def _vline(x: int, y0: int, y1: int, t: int) -> Rect:
    return Rect(x - t // 2, y0 - t // 2, t, y1 - y0 + t)


def _hline(y: int, x0: int, x1: int, t: int) -> Rect:
    return Rect(x0 - t // 2, y - t // 2, x1 - x0 + t, t)


def _limit(rects: List[Rect]) -> List[Rect]:
    if len(rects) > MAX_ITEMS:
        raise ValueError(f"線が多すぎます（{MAX_ITEMS} 本まで）。マスを大きくしてください")
    return rects


@dataclass(frozen=True)
class Sheet:
    width: int                      # 画像の幅（px）
    height: int
    thin: List[Rect]                # 細い線
    bold: List[Rect]                # 太い線（外枠・何本おきかの線）
    dots: List[Rect]                # 点線（マス目の十字）
    area: Rect                      # 線を引いた範囲（外枠）
    columns: int
    rows: int


def _area(w_mm: float, h_mm: float, margin_mm: float, cols: int, rows: int, cw_mm: float, ch_mm: float):
    if cols < 1 or rows < 1:
        raise ValueError("余白が大きすぎるか、マスが大きすぎて、1マスも入りません")
    x0 = (w_mm - cols * cw_mm) / 2           # 余りは左右・上下に半分ずつ（真ん中にそろえる）
    y0 = (h_mm - rows * ch_mm) / 2
    return x0, y0


def grid_sheet(key: str, landscape: bool, dpi: int, margin_mm: float, step_mm: float,
               line_mm: float, bold_every: int = 0) -> Sheet:
    """方眼。bold_every 本ごとに太い線にする（0 なら外枠だけ太い）。"""
    w_mm, h_mm = paper_mm(key, landscape)
    W, H = paper_px(key, landscape, dpi)
    cols = fit_count(w_mm - 2 * margin_mm, step_mm)
    rows = fit_count(h_mm - 2 * margin_mm, step_mm)
    x0, y0 = _area(w_mm, h_mm, margin_mm, cols, rows, step_mm, step_mm)
    xs = positions(x0, step_mm, cols + 1, dpi)
    ys = positions(y0, step_mm, rows + 1, dpi)
    t, tb = line_px(line_mm, dpi), line_px(line_mm * 2, dpi)
    thin, bold = [], []
    for i, x in enumerate(xs):
        heavy = i in (0, cols) or (bold_every and i % bold_every == 0)
        (bold if heavy else thin).append(_vline(x, ys[0], ys[-1], tb if heavy else t))
    for j, y in enumerate(ys):
        heavy = j in (0, rows) or (bold_every and j % bold_every == 0)
        (bold if heavy else thin).append(_hline(y, xs[0], xs[-1], tb if heavy else t))
    area = Rect(xs[0], ys[0], xs[-1] - xs[0], ys[-1] - ys[0])
    return Sheet(W, H, _limit(thin), bold, [], area, cols, rows)


def ruled_sheet(key: str, landscape: bool, dpi: int, margin_mm: float, step_mm: float,
                line_mm: float) -> Sheet:
    """罫線（横線だけ）。"""
    w_mm, h_mm = paper_mm(key, landscape)
    W, H = paper_px(key, landscape, dpi)
    rows = fit_count(h_mm - 2 * margin_mm, step_mm)
    _, y0 = _area(w_mm, h_mm, margin_mm, 1, rows, w_mm - 2 * margin_mm, step_mm)
    x0, x1 = px(margin_mm, dpi), px(w_mm - margin_mm, dpi)
    ys = positions(y0, step_mm, rows + 1, dpi)
    t = line_px(line_mm, dpi)
    thin = [_hline(y, x0, x1, t) for y in ys]
    return Sheet(W, H, _limit(thin), [], [], Rect(x0, ys[0], x1 - x0, ys[-1] - ys[0]), 1, rows)


def _dashes(fixed: int, a: int, b: int, dash: int, t: int, vertical: bool) -> List[Rect]:
    out, p = [], a + dash // 2
    while p + dash <= b - dash // 2:
        out.append(Rect(fixed - t // 2, p, t, dash) if vertical else Rect(p, fixed - t // 2, dash, t))
        p += dash * 2
    return out


def masu_sheet(key: str, landscape: bool, dpi: int, margin_mm: float, step_mm: float,
               line_mm: float, cross: bool = True) -> Sheet:
    """マス目（漢字の練習のような、正方形のマス）。cross なら、マスの中に十字の点線。"""
    sheet = grid_sheet(key, landscape, dpi, margin_mm, step_mm, line_mm, 0)
    dots: List[Rect] = []
    if cross:
        w_mm, h_mm = paper_mm(key, landscape)
        x0, y0 = _area(w_mm, h_mm, margin_mm, sheet.columns, sheet.rows, step_mm, step_mm)
        xs = positions(x0 + step_mm / 2, step_mm, sheet.columns, dpi)
        ys = positions(y0 + step_mm / 2, step_mm, sheet.rows, dpi)
        a = sheet.area
        dash = max(2, px(1.0, dpi))          # 1mm の点と、1mm のすき間
        t = line_px(line_mm, dpi)
        for x in xs:
            dots += _dashes(x, a.y, a.y + a.h, dash, t, True)
        for y in ys:
            dots += _dashes(y, a.x, a.x + a.w, dash, t, False)
    return Sheet(sheet.width, sheet.height, sheet.thin, sheet.bold, _limit(dots), sheet.area,
                 sheet.columns, sheet.rows)


def genkou_cell_mm(w_mm: float, h_mm: float, margin_mm: float) -> float:
    """原稿用紙の1マスの大きさ（mm）。20字×20行と、行のすき間・真ん中の柱が入る大きさ。

    用紙と余白から計算した値（A4 横・余白 10mm なら 9.5mm）。市販の原稿用紙の決まりではない。
    """
    units = GENKOU_COLS * (1 + GENKOU_GAP) + GENKOU_CENTER
    s = min((w_mm - 2 * margin_mm) / units, (h_mm - 2 * margin_mm) / GENKOU_ROWS)
    if s < 3:
        raise ValueError("用紙が小さすぎて、原稿用紙のマスが入りません")
    return s


def genkou_sheet(key: str, landscape: bool, dpi: int, margin_mm: float, line_mm: float) -> Sheet:
    """原稿用紙風（縦書き・1行20字×20行。右の10行と左の10行のあいだに柱）。"""
    w_mm, h_mm = paper_mm(key, landscape)
    W, H = paper_px(key, landscape, dpi)
    s = genkou_cell_mm(w_mm, h_mm, margin_mm)
    g = s * GENKOU_GAP
    total_w = GENKOU_COLS * (s + g) + s * GENKOU_CENTER
    x0 = (w_mm - total_w) / 2
    y0 = (h_mm - GENKOU_ROWS * s) / 2
    t, tb = line_px(line_mm, dpi), line_px(line_mm * 2, dpi)
    ys = positions(y0, s, GENKOU_ROWS + 1, dpi)
    thin: List[Rect] = []
    x = x0 + g / 2
    lefts = []
    for i in range(GENKOU_COLS):
        if i == GENKOU_COLS // 2:
            x += s * GENKOU_CENTER - g     # 柱のぶん（両側のすき間は柱に含める）
        lefts.append(x)
        x += s + g
    for left in lefts:
        xa, xb = px(left, dpi), px(left + s, dpi)
        thin.append(_vline(xa, ys[0], ys[-1], t))
        thin.append(_vline(xb, ys[0], ys[-1], t))
        for y in ys:
            thin.append(_hline(y, xa, xb, t))
    fx0, fx1 = px(x0, dpi), px(x0 + total_w, dpi)
    bold = [_vline(fx0, ys[0], ys[-1], tb), _vline(fx1, ys[0], ys[-1], tb),
            _hline(ys[0], fx0, fx1, tb), _hline(ys[-1], fx0, fx1, tb)]
    c0 = px(lefts[GENKOU_COLS // 2 - 1] + s + g / 2, dpi)    # 柱の両側の線
    c1 = px(lefts[GENKOU_COLS // 2] - g / 2, dpi)
    bold += [_vline(c0, ys[0], ys[-1], t), _vline(c1, ys[0], ys[-1], t)]
    return Sheet(W, H, _limit(thin), bold, [], Rect(fx0, ys[0], fx1 - fx0, ys[-1] - ys[0]),
                 GENKOU_COLS, GENKOU_ROWS)


def clip(r: Rect, width: int, height: int):
    """キャンバスの外にはみ出した分を切る。全部はみ出したら None。"""
    x0, y0 = max(0, r.x), max(0, r.y)
    x1, y1 = min(width, r.x + r.w), min(height, r.y + r.h)
    if x1 <= x0 or y1 <= y0:
        return None
    return Rect(x0, y0, x1 - x0, y1 - y0)


# ---- ステップ1-14：はがき -------------------------------------------------

@dataclass(frozen=True)
class CardPlan:
    width: int          # 塗り足しを含めた画像の幅（px）
    height: int
    trim: Rect          # 仕上がり（切りそろえたあと）の範囲
    safe: Rect          # 文字や顔を入れておく範囲（仕上がりの内側）
    bleed_px: int


def card_plan(landscape: bool, dpi: int, bleed_mm: float, safe_mm: float) -> CardPlan:
    """はがき（100×148mm）に、まわりの塗り足しと、内側の安全な範囲をつけた大きさ。

    塗り足し・内側の幅は目安で、決まりではない。印刷所によって求める幅は違う。
    """
    check_dpi(dpi)
    check_mm("塗り足し", bleed_mm, 0, 5)
    check_mm("内側の余白", safe_mm, 0, 15)
    w_mm, h_mm = paper_mm("hagaki", landscape)
    b = px(bleed_mm, dpi)
    tw, th = px(w_mm, dpi), px(h_mm, dpi)
    W, H = tw + 2 * b, th + 2 * b
    check_image_size(W, H)
    s = px(safe_mm, dpi)
    return CardPlan(W, H, Rect(b, b, tw, th), Rect(b + s, b + s, tw - 2 * s, th - 2 * s), b)


def cover_size(src_w: int, src_h: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    """縦横の比を保ったまま、box をすき間なく覆う大きさと、真ん中に置く位置 (w, h, x, y)。

    はみ出した分は、box の外（切り落とされる側）に出る。
    """
    if min(src_w, src_h, box_w, box_h) <= 0:
        raise ValueError("大きさは1以上にしてください")
    k = max(box_w / src_w, box_h / src_h)
    w, h = max(box_w, math.ceil(src_w * k - 1e-9)), max(box_h, math.ceil(src_h * k - 1e-9))
    check_image_size(w, h)
    return w, h, (box_w - w) // 2, (box_h - h) // 2


def contain_size(src_w: int, src_h: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    """縦横の比を保ったまま、box の中に全体が入る大きさと、真ん中に置く位置 (w, h, x, y)。"""
    if min(src_w, src_h, box_w, box_h) <= 0:
        raise ValueError("大きさは1以上にしてください")
    k = min(box_w / src_w, box_h / src_h)
    w, h = max(1, min(box_w, round(src_w * k))), max(1, min(box_h, round(src_h * k)))
    return w, h, (box_w - w) // 2, (box_h - h) // 2
