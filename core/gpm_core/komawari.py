# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-44：漫画のコマ割りの計算（core.layout）。標準ライブラリだけで動く。

GIMP を呼ぶ前に、ここで「どこに、何 px の枠を引くか」だけを決める。

- 長さは mm で受け取る。コマの辺の位置を mm で出してから、辺ごとに 1 回だけ px に直す
  （コマの幅を丸めてから足すと、右へ行くほどずれがたまる）
- 枠線はコマの内側に引く。コマの四角の外の辺が枠線の外の辺なので、コマの間隔は決めた mm のまま
- 読む向きは、右から左（日本の右綴じの漫画）を最初の値にする。コマ 1 は右上
- 作る前に、画像の大きさの上限を確かめる（T03）
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from . import paper
from .safety import check_image_size

# 原稿の形（mm、縦向きの幅×高さ）。
# - toukou：投稿用。B4 の原稿用紙（257×364mm）に、仕上がり 220×310mm・塗り足し 10mm（240×330mm）・基本枠 180×270mm。
#   同人誌印刷所の金沢印刷「原稿用紙の基本ルール」の投稿サイズ。基本枠 180×270mm は、CLIP STUDIO の公式 TIPS
#   （持ち込み用漫画原稿）が B4 の原稿用紙の基本枠として「ほとんどの出版社の指定と一致」とする値と同じ。
# - b5：仕上がり 182×257mm の本。基本枠 150×220mm は、同人誌印刷所オレンジ工房「原稿の作り方」の内枠と同じ。
# - b4・a4：仕上がり 257×364mm・210×297mm の本。基本枠は、このツールで決めた目安（印刷所や出版社の決まりではない）。
PAPER_KEYS = ("toukou", "b4", "b5", "a4")
TOUKOU_PAPER, TOUKOU_TRIM, TOUKOU_BLEED = (257.0, 364.0), (220.0, 310.0), 10.0
INNER = {"toukou": (180.0, 270.0), "b4": (180.0, 270.0), "b5": (150.0, 220.0), "a4": (170.0, 250.0)}
LABELS = {"toukou": "投稿用（B4 の原稿用紙・仕上がり 220×310mm）", "b4": "B4（仕上がり 257×364mm の本）",
          "b5": "B5（仕上がり 182×257mm の本）", "a4": "A4（仕上がり 210×297mm の本）"}
INNER_NOTE = {"toukou": "金沢印刷の投稿サイズ", "b5": "オレンジ工房の B5 の内枠", "b4": "このツールの目安", "a4": "このツールの目安"}
BLEED = (0.0, 5.0, 3.0)            # 塗り足し（裁ち落とし）の幅の範囲と最初の値（mm）
SIDE_GAP = (0.0, 15.0, 5.0)        # 左右に並んだコマの間隔
TIER_GAP = (0.0, 20.0, 9.0)        # 段と段の間隔
LINE = (0.1, 3.0, 0.8)             # 枠線の太さ
MAX_TIERS, MAX_PER_TIER, MAX_PANELS = 6, 4, 12
GOOD_PANELS = 8                    # 1 ページに多くても 8 コマ（小学館 まんが家養成講座）
MIN_PANEL_MM = 10.0
GOOD_DPI = 600

_COUNTS = re.compile(r"[0-9]{1,2}(?:(?:\s*[,、]\s*|\s+)[0-9]{1,2}){0,9}")


class KomaError(ValueError):
    pass


@dataclass(frozen=True)
class Panel:
    number: int        # 読む順（1 から）
    tier: int          # 上から何段目か（1 から）
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Plan:
    width: int                 # 塗り足しを含めた画像の大きさ（px）
    height: int
    dpi: int
    trim: paper.Rect           # 仕上がり（切りそろえたあと）
    bleed_box: paper.Rect      # 塗り足しの外の線（投稿用のほかは、画像の端と同じ）
    inner: paper.Rect          # 基本枠
    panels: Tuple[Panel, ...]
    line: int                  # 枠線の太さ（px）
    rtl: bool
    notes: Tuple[str, ...]


def _mm(name: str, v, rng) -> float:
    try:
        return paper.check_mm(name, v, rng[0], rng[1])
    except ValueError as e:
        raise KomaError(str(e)) from None


def parse_counts(text: str, name: str, lo: int, hi: int) -> List[int]:
    """"2,1,3" のような数の並び。数字と区切りだけを受け取る。全角の数字と「，」は半角に直してから読む。"""
    if not isinstance(text, str) or len(text) > 60:
        raise KomaError(f"{name}は「2,1,3」のように、数を , で区切って書いてください")
    t = unicodedata.normalize("NFKC", text).strip()
    if not _COUNTS.fullmatch(t):
        raise KomaError(f"{name}は「2,1,3」のように、数字を「,」か「、」で 1 つずつ区切って書いてください（「1,,2」のような空きは断ります）")
    out = [int(v) for v in re.split(r"\s*[,、]\s*|\s+", t)]
    if any(not lo <= n <= hi for n in out):
        raise KomaError(f"{name}は、1 つずつ {lo}〜{hi} にしてください")
    return out


def edges(start_mm: float, length_mm: float, weights: Sequence[int], gap_mm: float, dpi: int) -> List[Tuple[int, int]]:
    """長さを weights の比で分け、すき間 gap_mm をあけた区間（px の始まりと終わり）を返す。"""
    room = length_mm - gap_mm * (len(weights) - 1)
    total = sum(weights)
    out, pos = [], start_mm
    for w in weights:
        size = room * w / total
        out.append((paper.px(pos, dpi), paper.px(pos + size, dpi)))
        pos += size + gap_mm
    return out


def mm_of(px_len: float, dpi: float) -> float:
    return px_len * paper.MM_PER_INCH / dpi


def plan(key: str, dpi: int, rows: str, heights: str = "", bleed_mm: float = BLEED[2],
         side_gap_mm: float = SIDE_GAP[2], tier_gap_mm: float = TIER_GAP[2], line_mm: float = LINE[2],
         inner_mm: Optional[Tuple[float, float]] = None, rtl: bool = True) -> Plan:
    if key not in PAPER_KEYS:
        raise KomaError(f"用紙は {'・'.join(k.upper() for k in PAPER_KEYS)} から選んでください")
    try:
        paper.check_dpi(dpi)
    except ValueError as e:
        raise KomaError(str(e)) from None
    bleed = _mm("塗り足し", bleed_mm, BLEED)
    side = _mm("左右の間隔", side_gap_mm, SIDE_GAP)
    tier = _mm("段の間隔", tier_gap_mm, TIER_GAP)
    line = _mm("枠線の太さ", line_mm, LINE)
    counts = parse_counts(rows, "段ごとのコマの数", 1, MAX_PER_TIER)
    if len(counts) > MAX_TIERS:
        raise KomaError(f"段は {MAX_TIERS} 段までにしてください")
    if sum(counts) > MAX_PANELS:
        raise KomaError(f"コマは 1 ページ {MAX_PANELS} コマまでにしてください")
    hs = parse_counts(heights, "段の高さの比", 1, 9) if str(heights).strip() else [1] * len(counts)
    if len(hs) != len(counts):
        raise KomaError(f"段の高さの比は、段の数（{len(counts)}）と同じ数だけ書いてください")
    if key == "toukou":                       # 紙の上に、仕上がりと塗り足しを真ん中にとる
        tw_mm, th_mm = TOUKOU_TRIM
        bleed = TOUKOU_BLEED
        cw_mm, ch_mm = TOUKOU_PAPER
    else:
        tw_mm, th_mm = paper.paper_mm(key)
        cw_mm, ch_mm = tw_mm + 2 * bleed, th_mm + 2 * bleed
    tx_mm, ty_mm = (cw_mm - tw_mm) / 2, (ch_mm - th_mm) / 2
    iw, ih = inner_mm if inner_mm else INNER[key]
    iw = _mm("基本枠の幅", iw, (50.0, tw_mm))
    ih = _mm("基本枠の高さ", ih, (50.0, th_mm))
    x0_mm, y0_mm = tx_mm + (tw_mm - iw) / 2, ty_mm + (th_mm - ih) / 2
    W, H = paper.px(cw_mm, dpi), paper.px(ch_mm, dpi)
    check_image_size(W, H)
    t = paper.line_px(line, dpi)
    tiers = edges(y0_mm, ih, hs, tier, dpi)
    panels, n = [], 0
    for ti, ((ya, yb), c) in enumerate(zip(tiers, counts), 1):
        cols = edges(x0_mm, iw, [1] * c, side, dpi)
        if rtl:
            cols = cols[::-1]
        for xa, xb in cols:
            n += 1
            if mm_of(min(xb - xa, yb - ya), dpi) < MIN_PANEL_MM:
                raise KomaError(f"コマ {n} が {MIN_PANEL_MM:g}mm より小さくなります。コマの数か間隔を減らしてください")
            panels.append(Panel(n, ti, xa, ya, xb - xa, yb - ya))
    def box(x_mm, y_mm, w_mm, h_mm):
        x, y = paper.px(x_mm, dpi), paper.px(y_mm, dpi)
        return paper.Rect(x, y, paper.px(x_mm + w_mm, dpi) - x, paper.px(y_mm + h_mm, dpi) - y)
    trim = box(tx_mm, ty_mm, tw_mm, th_mm)
    bleed_box = box(tx_mm - bleed, ty_mm - bleed, tw_mm + 2 * bleed, th_mm + 2 * bleed)
    ix, iy = paper.px(x0_mm, dpi), paper.px(y0_mm, dpi)
    inner = paper.Rect(ix, iy, paper.px(x0_mm + iw, dpi) - ix, paper.px(y0_mm + ih, dpi) - iy)
    notes = []
    if n > GOOD_PANELS:
        notes.append(f"注意：{n} コマあります。1 ページに多くても {GOOD_PANELS} コマまでが読みやすい目安です")
    if dpi < GOOD_DPI:
        notes.append(f"注意：{dpi}dpi です。白黒の漫画原稿は {GOOD_DPI}dpi 以上で作ることが多いので、入稿先の決まりを確かめてください")
    if len(counts) > 1 and max(counts) > 1 and side >= tier:
        notes.append("注意：左右の間隔が段の間隔より広いと、となりのコマより下のコマへ先に目が行くことがあります")
    if key in ("b4", "a4"):
        notes.append(f"注意：{LABELS[key]}の基本枠 {iw:g}×{ih:g}mm は、このツールの目安です。入稿先に決まりがあれば、そちらに合わせてください")
    if bleed == 0:
        notes.append("注意：塗り足しが 0mm です。ページの端まで絵を描くと、切りそろえたときに白い線が出ることがあります")
    return Plan(W, H, dpi, trim, bleed_box, inner, tuple(panels), t, rtl, tuple(notes))


def ring(p: Panel, t: int) -> List[paper.Rect]:
    """コマの内側に引く、太さ t の枠線（上・下・左・右の 4 本の四角）。"""
    t = max(1, min(t, p.w // 2, p.h // 2))
    return [paper.Rect(p.x, p.y, p.w, t), paper.Rect(p.x, p.y + p.h - t, p.w, t),
            paper.Rect(p.x, p.y + t, t, p.h - 2 * t), paper.Rect(p.x + p.w - t, p.y + t, t, p.h - 2 * t)]


def inside(p: Panel, t: int) -> paper.Rect:
    """枠線の内側（絵を描く範囲）。"""
    return paper.Rect(p.x + t, p.y + t, p.w - 2 * t, p.h - 2 * t)


def gaps(pl: Plan) -> Tuple[List[int], List[int]]:
    """左右に並んだコマの間隔と、段と段の間隔（px）。"""
    side, tier = [], []
    by = {}
    for p in pl.panels:
        by.setdefault(p.tier, []).append(p)
    for row in by.values():
        xs = sorted(row, key=lambda p: p.x)
        side += [b.x - (a.x + a.w) for a, b in zip(xs, xs[1:])]
    rows = [by[k][0] for k in sorted(by)]
    tier += [b.y - (a.y + a.h) for a, b in zip(rows, rows[1:])]
    return side, tier


def summary(key: str, pl: Plan, bleed_mm: float) -> str:
    counts = {}
    for p in pl.panels:
        counts[p.tier] = counts.get(p.tier, 0) + 1
    where = "右上" if pl.rtl else "左上"
    iw, ih = INNER[key]
    if key == "toukou":
        (cw, ch), (w, h), b = TOUKOU_PAPER, TOUKOU_TRIM, TOUKOU_BLEED
        head = f"投稿用（B4 の原稿用紙 {cw:g}×{ch:g}mm、仕上がり {w:g}×{h:g}mm・塗り足し {b:g}mm"
    else:
        _, w, h = paper.PAPERS[key]
        head = f"{paper.PAPERS[key][0]}（仕上がり {w:g}×{h:g}mm・塗り足し {bleed_mm:g}mm"
    return (f"{head}・基本枠 {iw:g}×{ih:g}mm〔{INNER_NOTE[key]}〕・{pl.dpi}dpi、{pl.width}×{pl.height}px）に、"
            f"{len(counts)} 段・{len(pl.panels)} コマの枠を作りました。コマ 1 は{where}です")


def channel_name(p: Panel) -> str:
    return f"コマ {p.number}（{p.tier} 段目）"
