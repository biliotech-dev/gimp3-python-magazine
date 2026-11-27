# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""商品のメイン画像の目安チェック（core.check、ステップ3-49）。標準ライブラリだけで動く。

白い背景・商品の大きさ・長辺の画素数を、画素の数だけで測る。GIMP は使わない。
決まりの値は、モールが変えることがあるので、呼ぶ側から渡す（既定は 2026-11-19 に確かめた値）。
出すのは「目安」だけ。文字・ロゴ・小道具・商品の数などは、目で確かめる。
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import List, Optional, Tuple

MAX_PIXELS = 4_000_000
WHITE = b"\xff\xff\xff\xff"
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".tif": "TIFF", ".tiff": "TIFF", ".gif": "GIF"}
MODES = {"preview": "見るだけ（印をつけない）", "mark": "印のレイヤーを足す"}


class MainImageError(ValueError):
    pass


@dataclass(frozen=True)
class Rules:
    min_long: int = 500
    zoom_long: int = 1000
    max_long: int = 10000
    fill_pct: int = 85
    near: int = 235          # 赤・緑・青のどれもこの値以上なら「白に近い」


@dataclass
class Edge:
    total: int
    white: int
    near: int
    clear: int
    other: int
    top: Tuple[int, int, int]


def make_rules(min_long: int, zoom_long: int, max_long: int, fill_pct: int) -> Rules:
    for name, v in (("いちばん小さい長辺", min_long), ("ズームの長辺", zoom_long), ("いちばん大きい長辺", max_long)):
        if not 1 <= v <= 30000:
            raise MainImageError(f"{name}は 1〜30000px にしてください（{v}）")
    if not min_long <= zoom_long <= max_long:
        raise MainImageError(f"長辺の値の順がちがいます（{min_long} ≦ {zoom_long} ≦ {max_long} にしてください）")
    if not 1 <= fill_pct <= 100:
        raise MainImageError(f"商品の大きさは 1〜100% にしてください（{fill_pct}）")
    return Rules(min_long, zoom_long, max_long, fill_pct)


def analysis_scale(w: int, h: int, max_pixels: int = MAX_PIXELS) -> int:
    s = 1
    while (w // s) * (h // s) > max_pixels:
        s += 1
    return s


def naive_white_ratio(rgba: bytes, near: int = 240) -> float:
    """失敗 1 の測り方：どの色も near 以上の画素の割合（純白かどうかは見ていない）。"""
    n = len(rgba) // 4
    ok = sum(1 for i in range(0, len(rgba), 4) if min(rgba[i], rgba[i + 1], rgba[i + 2]) >= near)
    return ok / n


def naive_fill(rgba: bytes) -> float:
    """失敗 2 の測り方：白でない画素の数 ÷ 全部の画素。"""
    n = len(rgba) // 4
    return sum(1 for i in range(0, len(rgba), 4) if rgba[i:i + 4] != WHITE) / n


def white_box(rgba: bytes, w: int, h: int) -> Tuple[Optional[Tuple[int, int, int, int]], int]:
    """純白（不透明の 255,255,255）でない画素を囲む四角 (x0, y0, x1, y1)（x1・y1 は含まない）と、透明な画素の数。"""
    if len(rgba) != w * h * 4:
        raise MainImageError("画素の数が合いません")
    row_len = w * 4
    white_row = WHITE * w
    x0, y0, x1, y1 = w, h, -1, -1
    clear = 0
    for y in range(h):
        row = rgba[y * row_len:(y + 1) * row_len]
        clear += w - row[3::4].count(255)
        if row == white_row:
            continue
        a = (row_len - len(row.lstrip(b"\xff"))) // 4
        b = (len(row.rstrip(b"\xff")) - 1) // 4
        x0, x1 = min(x0, a), max(x1, b)
        y0, y1 = min(y0, y), y
    if x1 < 0:
        return None, clear
    return (x0, y0, x1 + 1, y1 + 1), clear


def edge_stats(rgba: bytes, near: int = Rules.near) -> Edge:
    """画像の 4 辺の端の画素を、純白・白に近い・透明・ほかの色に分けて数える。"""
    white = nr = clear = other = 0
    colors: Counter = Counter()
    for i in range(0, len(rgba), 4):
        r, g, b, a = rgba[i:i + 4]
        if a < 255:
            clear += 1
        elif r == g == b == 255:
            white += 1
        elif min(r, g, b) >= near:
            nr += 1
            colors[(r, g, b)] += 1
        else:
            other += 1
            colors[(r, g, b)] += 1
    top = colors.most_common(1)[0][0] if colors else (255, 255, 255)
    return Edge(len(rgba) // 4, white, nr, clear, other, top)


def file_kind(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    for suf, kind in FORMATS.items():
        if name.lower().endswith(suf):
            return kind
    return ""


def pct(a: int, b: int) -> int:
    return round(a * 100 / b) if b else 0


def judge(W: int, H: int, s: int, edge: Edge, box, clear: int, n_pixels: int, rules: Rules,
          file_name: Optional[str]) -> Tuple[List[str], int]:
    """結果の文（○ △ × つき）と、× の数。box は 1/s に縮めた画像での四角。"""
    out: List[str] = []
    bad = 0
    long = max(W, H)
    if long < rules.min_long or long > rules.max_long:
        bad += 1
        out.append(f"× 長辺 {long}px（{rules.min_long}〜{rules.max_long}px の外）")
    elif long < rules.zoom_long:
        out.append(f"△ 長辺 {long}px（{rules.min_long}px 以上。{rules.zoom_long}px より小さいので、拡大の表示は効かない目安）")
    else:
        out.append(f"○ 長辺 {long}px（{rules.zoom_long}〜{rules.max_long}px）")
    if edge.white == edge.total:
        out.append(f"○ 背景：端の画素 {edge.total} 個が、全部純白（255,255,255）")
        bg_ok = True
    else:
        bad += 1
        bg_ok = False
        r, g, b = edge.top
        if edge.clear:
            out.append(f"× 背景：端の画素の {pct(edge.clear, edge.total)}% が透明（白に見えるとは限りません）")
        if edge.near:
            out.append(f"× 背景：端の画素の {pct(edge.near, edge.total)}% が、純白ではない白に近い色"
                       f"（いちばん多い色 {r},{g},{b}）")
        if edge.other:
            out.append(f"× 背景：端の画素の {pct(edge.other, edge.total)}% が白ではない色"
                       f"（枠・色の背景・端で切れた商品かもしれません）")
    if not bg_ok:
        out.append("－ 商品の大きさ：背景が純白ではないので、測りませんでした")
    elif box is None:
        bad += 1
        out.append("× 商品の大きさ：純白でない画素がありません（真っ白な画像です）")
    else:
        x0, y0, x1, y1 = (v * s for v in box)
        x1, y1 = min(x1, W), min(y1, H)
        bw, bh = x1 - x0, y1 - y0
        side = max(pct(bw, W), pct(bh, H))
        mark = "○" if side >= rules.fill_pct else "×"
        bad += mark == "×"
        out.append(f"{mark} 商品の大きさ：囲む四角 {bw}×{bh}px（位置 {x0},{y0}）・横 {pct(bw, W)}%・縦 {pct(bh, H)}%"
                   f"・大きい方 {side}%（{rules.fill_pct}% 以上が目安）")
    if clear and edge.clear == 0:
        out.append(f"△ 透明な画素が {pct(clear, n_pixels)}% あります（モールでの見え方を確かめてください）")
    kind = file_kind(file_name)
    if kind is None:
        out.append("△ まだファイルに書き出していません（JPEG・PNG・TIFF・GIF で書き出してから、もう一度測ってください）")
    elif kind == "":
        out.append("△ 開いているファイルは JPEG・PNG・TIFF・GIF ではありません（書き出したファイルで、もう一度測ってください）")
    if s > 1:
        out.append(f"大きい画像なので、商品の大きさは 1/{s} に縮めて測りました（端の画素は縮めずに見ました）")
    out.append(f"目安：× が {bad} 個" if bad else
               "目安：測った項目に × はありません（文字・ロゴ・小道具・商品の数は、目で確かめてください）")
    return out, bad
