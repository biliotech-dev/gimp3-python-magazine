# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-17：入稿前チェック（GIMP がなくても動く部分）。

- 仕上がりの紙の大きさと塗り足しから、画像の「実際の解像度」（画素の数 ÷ 印刷する長さ）を出す。
  画像に書かれた解像度（ppi の数字）だけでは決めない
- 塗り足しの帯が、透明のまま・白いままになっていないかを見る
- 総インキ量（C・M・Y・K の合計 %）を、選んだ CMYK のプロファイルで出す。プロファイルがなければ測らない
- 結果は目安。「合格」とは言わない（印刷所のチェックと、自分の目での確かめが要る）
"""
from __future__ import annotations

from array import array
from collections import Counter, namedtuple
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import paper

SIZES: Dict[str, Tuple[str, float, float]] = dict(paper.PAPERS)
SIZES["meishi"] = ("名刺", 55.0, 91.0)          # 日本でよく使う名刺の大きさ（縦向きの幅×高さ）
MAX_PIXELS = 40_000_000
PAPER_BAND = 0.9                                # 帯の 9 割以上が紙の白なら、塗り足しが白いまま
MM_TOL = 0.5                                    # 大きさの比べ方の許し（mm）
WHITE = 0xFFFFFFFF                              # R'G'B'A u8 を 4 バイトの整数として見た白（不透明）
NOTE = "結果は目安です。最後は印刷所のチェックと、自分の目で確かめてください"

Item = namedtuple("Item", "mark label text")    # mark：○（目安を満たす）・△（見てほしい）・×（直す）・－（測れない）


class PreflightError(ValueError):
    pass


def check_pixels(w: int, h: int) -> None:
    if w * h > MAX_PIXELS:
        raise PreflightError(f"画像が大きすぎます（{w}×{h}。{MAX_PIXELS // 10_000:,} 万画素まで）")


def target_mm(size: str, img_w: int, img_h: int, bleed_mm: float) -> Tuple[float, float, bool]:
    """塗り足しを含めた、印刷する長さ（幅, 高さ, 横向きか）。向きは画像の縦横で決める。"""
    if size not in SIZES:
        raise PreflightError(f"知らない仕上がりの大きさです: {str(size)[:20]}")
    if not 0 <= bleed_mm <= 5:
        raise PreflightError("塗り足しは 0〜5mm にしてください")
    _label, w, h = SIZES[size]
    landscape = img_w > img_h
    if landscape:
        w, h = h, w
    return w + 2 * bleed_mm, h + 2 * bleed_mm, landscape


def size_items(size: str, img_w: int, img_h: int, tag_ppi: float, bleed_mm: float, min_ppi: int) -> Tuple[List[Item], int]:
    """解像度と大きさ（塗り足し）の結果。戻り値：（結果, 塗り足しの帯の太さ px）。"""
    label = SIZES[size][0]
    tw, th, landscape = target_mm(size, img_w, img_h, bleed_mm)
    ppi_w, ppi_h = img_w / (tw / paper.MM_PER_INCH), img_h / (th / paper.MM_PER_INCH)
    eff = min(ppi_w, ppi_h)
    items = []
    mark = "○" if round(eff) >= min_ppi else "×"                # 表に出す数（四捨五入）で比べる
    items.append(Item(mark, "解像度", f"{label}（塗り足し {bleed_mm:g}mm を含む {tw:g}×{th:g}mm）に印刷すると {eff:.0f}ppi（目安 {min_ppi}ppi 以上）"))
    if abs(tag_ppi - eff) > 1:
        items.append(Item("△", "画像に書かれた解像度", f"{tag_ppi:.0f}ppi と書かれています（実際は {eff:.0f}ppi）。印刷所によっては、この数字を見ます"))
    # 縦横の比：実際の解像度で長さに直して比べる
    got_w, got_h = img_w / eff * paper.MM_PER_INCH, img_h / eff * paper.MM_PER_INCH
    trim_w, trim_h = tw - 2 * bleed_mm, th - 2 * bleed_mm
    if abs(got_w - tw) <= MM_TOL and abs(got_h - th) <= MM_TOL:
        items.append(Item("○", "大きさと塗り足し", f"縦横の比が、仕上がり＋塗り足し（{tw:g}×{th:g}mm）と合っています"))
    else:
        ppi_trim = min(img_w / (trim_w / paper.MM_PER_INCH), img_h / (trim_h / paper.MM_PER_INCH))
        tw2, th2 = img_w / ppi_trim * paper.MM_PER_INCH, img_h / ppi_trim * paper.MM_PER_INCH
        if bleed_mm > 0 and abs(tw2 - trim_w) <= MM_TOL and abs(th2 - trim_h) <= MM_TOL:
            items.append(Item("×", "大きさと塗り足し", f"仕上がりの大きさ（{trim_w:g}×{trim_h:g}mm）ちょうどで、塗り足しがありません"))
        else:
            items.append(Item("×", "大きさと塗り足し", f"縦横の比が合いません（{eff:.0f}ppi で {got_w:.1f}×{got_h:.1f}mm。ほしいのは {tw:g}×{th:g}mm）"))
    band = int(round(bleed_mm / paper.MM_PER_INCH * eff))
    return items, band


def edge_items(pixels: array, w: int, h: int, band: int) -> List[Item]:
    """pixels は R'G'B'A u8 を 4 バイトずつの整数にしたもの（array('I')）。"""
    items = []
    clear = _count_clear(pixels)
    if clear:
        items.append(Item("×", "透明なところ", f"{clear:,} 画素（{clear / (w * h) * 100:.1f}%）が透明です。印刷では紙の白になります"))
    else:
        items.append(Item("○", "透明なところ", "ありません"))
    if band <= 0:
        items.append(Item("－", "塗り足しの帯", "塗り足し 0mm なので、見ていません"))
        return items
    outer = _ring(pixels, w, h, 0, band)
    inner = _ring(pixels, w, h, band, band)
    o_white = _paper(outer)
    i_white = _paper(inner)
    if o_white >= PAPER_BAND and i_white < 0.5:              # 1〜2px ずれて塗ってあっても見つけられるように 9 割で見る
        items.append(Item("△", "塗り足しの帯", f"まわりの帯（{band}px）が紙の白のままです（白か透明 {o_white * 100:.0f}%、すぐ内側は {i_white * 100:.0f}%）。背景を、塗り足しの外の端までのばしてください"))
    else:
        items.append(Item("○", "塗り足しの帯", f"まわりの帯（{band}px）にも、絵がのびています（白か透明 {o_white * 100:.0f}%）"))
    return items


def _paper(rows: List[array]) -> float:
    """紙の色のままの割合（不透明な白と、まったくの透明＝0 を数える）。"""
    n = sum(len(r) for r in rows)
    return sum(r.count(WHITE) + r.count(0) for r in rows) / max(1, n)


def _count_clear(pixels: array) -> int:
    # 透明（A=0）を数える。下位 24 ビットの色は何でもよいので、A のバイトだけを取り出して数える
    alpha = memoryview(pixels).cast("B")[3::4]
    return alpha.tobytes().count(0)


def _ring(pixels: array, w: int, h: int, start: int, width: int) -> List[array]:
    """外から start 画素の位置から、幅 width の輪（上下の行と、左右の列の切れはし）。"""
    rows = []
    if 2 * (start + width) >= min(w, h):
        return [pixels]
    for y in list(range(start, start + width)) + list(range(h - start - width, h - start)):
        rows.append(pixels[y * w + start: y * w + w - start])
    for y in range(start + width, h - start - width):
        base = y * w
        rows.append(pixels[base + start: base + start + width])
        rows.append(pixels[base + w - start - width: base + w - start])
    return rows


def histogram(pixels: array) -> Dict[int, int]:
    """色（不透明なものだけ、R'G'B' を 3 バイトの整数）ごとの画素の数。"""
    counts: Dict[int, int] = {}
    for v, n in Counter(pixels).items():       # 数えるのは C の中なので速い。そのあと色ごとにまとめる
        if v >> 24:
            k = v & 0xFFFFFF
            counts[k] = counts.get(k, 0) + n
    return counts


def tac_items(hist: Dict[int, int], to_cmyk: Optional[Callable[[Tuple[int, int, int]], Tuple[float, float, float, float]]],
              limit: int, profile_name: str = "") -> List[Item]:
    if to_cmyk is None:
        return [Item("－", "総インキ量", "CMYK のプロファイルを選んでいないので、測っていません（印刷所が指定するプロファイルを選んでください）")]
    total = sum(hist.values()) or 1
    worst, worst_rgb, over = 0.0, (0, 0, 0), 0
    for k, n in hist.items():
        rgb = (k & 0xFF, (k >> 8) & 0xFF, (k >> 16) & 0xFF)
        tac = sum(to_cmyk(rgb)) * 100
        if tac > worst:
            worst, worst_rgb = tac, rgb
        if tac > limit:
            over += n
    mark = "×" if over else "○"
    text = f"いちばん多いところ {worst:.0f}%（色 {worst_rgb}）、目安 {limit}% を超える画素 {over:,}（{over / total * 100:.1f}%）"
    if profile_name:
        text += f"。プロファイル：{profile_name[:60]}"
    return [Item(mark, "総インキ量", text)]


def profile_item(name: Optional[str]) -> Item:
    if not name:
        return Item("△", "カラープロファイル", "画像にプロファイルが入っていません（GIMP の sRGB として計算しました）")
    return Item("○", "カラープロファイル", f"画像のプロファイル：{name[:60]}")


def lines(items: Iterable[Item]) -> List[str]:
    out = [f"  {it.mark} {it.label}：{it.text}" for it in items]
    return out + [NOTE]


def summary(items: Iterable[Item]) -> str:
    items = list(items)
    n = {m: sum(1 for it in items if it.mark == m) for m in "○△×－"}
    return f"直すところ × {n['×']}・見てほしいところ △ {n['△']}・目安を満たす ○ {n['○']}・測れない － {n['－']}"
