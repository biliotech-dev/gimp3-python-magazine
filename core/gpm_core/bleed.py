# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""塗り足しとトンボ（core.layout の続き、ステップ3-53）。標準ライブラリだけで動く。

できあがった絵（仕上がりの大きさ）のまわりに塗り足しを作り（鏡うつし・端の色をのばす・1 色）、
その外に日本式のトンボ（内トンボ・外トンボ・センタートンボ）を描く位置を決める。
mm と px は、利用者が選んだ解像度（dpi）で直す。画像についている解像度は信じない。GIMP は使わない。
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .safety import check_image_size

MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
FILLS = {"mirror": "鏡うつし（端で折り返す）", "extend": "端の色をのばす", "color": "1 色でぬる"}
MARKS = {"jp": "トンボあり（内・外・センター）", "none": "塗り足しだけ（トンボなし）"}
BLEED_MM = (0.5, 10.0, 3.0)      # 塗り足しの幅の範囲と最初の値
DPI = (72, 1200, 350)
MARGIN_MM = 10.0                 # 塗り足しの外の、トンボを描く余白
LINE_MM = 0.1                    # トンボの線の太さ（私が決めた値）
CENTER_MM = 5.0                  # センタートンボの横棒の、中心からの長さ
SAFE_MM = 5.0                    # 切れてはいけない文字の、仕上がりからの目安（三美印刷のガイド）
DPI_GAP = 0.02                   # 画像の解像度と、選んだ解像度がこれより離れていれば知らせる


class BleedError(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    w: int          # 仕上がり（元の絵）
    h: int
    dpi: int
    b: int          # 塗り足し（px）
    m: int          # トンボの余白（px）。トンボなしなら 0
    t: int          # トンボの線の太さ（px）

    @property
    def W(self) -> int:
        return self.w + 2 * (self.b + self.m)

    @property
    def H(self) -> int:
        return self.h + 2 * (self.b + self.m)

    @property
    def trim(self) -> Tuple[int, int, int, int]:
        o = self.b + self.m
        return o, o, self.w, self.h

    @property
    def bleed_box(self) -> Tuple[int, int, int, int]:
        return self.m, self.m, self.w + 2 * self.b, self.h + 2 * self.b


def mm_px(mm: float, dpi: float) -> int:
    return round(mm * dpi / 25.4)


def px_mm(px: float, dpi: float) -> float:
    return px * 25.4 / dpi


def _num(where: str, v, rng) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not rng[0] <= v <= rng[1]:
        raise BleedError(f"{where}は {rng[0]:g}〜{rng[1]:g} にしてください（いまは {v}）")
    return v


def make_plan(w: int, h: int, dpi: int, bleed_mm: float, marks: str) -> Plan:
    if marks not in MARKS:
        raise BleedError("トンボの選び方がちがいます")
    dpi = int(_num("解像度（dpi）", dpi, DPI))
    bleed_mm = _num("塗り足し（mm）", bleed_mm, BLEED_MM)
    b = max(1, mm_px(bleed_mm, dpi))
    if b > min(w, h):
        raise BleedError(f"絵が小さすぎます（{w}×{h}px に、塗り足し {b}px）")
    p = Plan(w, h, dpi, b, mm_px(MARGIN_MM, dpi) if marks == "jp" else 0, max(1, mm_px(LINE_MM, dpi)))
    check_image_size(p.W, p.H)
    return p


def dpi_note(image_dpi: float, dpi: int) -> Optional[str]:
    if abs(image_dpi - dpi) > dpi * DPI_GAP:
        return (f"画像の解像度は {image_dpi:g}dpi ですが、選んだ {dpi}dpi で mm を px に直しました。"
                "印刷所の指定の解像度か、確かめてください")
    return None


def pad(px: bytes, w: int, h: int, b: int, fill: str, color: Sequence[int] = (255, 255, 255, 255)) -> bytes:
    """RGBA 8 ビットの絵のまわりに、幅 b の塗り足しをつける。（w+2b）×（h+2b）の画素を返す。"""
    if fill not in FILLS:
        raise BleedError("塗り足しの作り方の選び方がちがいます")
    if len(px) != w * h * 4:
        raise BleedError("画素の数が合いません")
    if b > min(w, h):
        raise BleedError("塗り足しが絵より大きくなっています")
    src = array("I")
    src.frombytes(px)
    W = w + 2 * b
    if fill == "color":
        c = array("I")
        c.frombytes(bytes(color))
        out = array("I", c * (W * (h + 2 * b)))
        for y in range(h):
            o = (y + b) * W + b
            out[o:o + w] = src[y * w:(y + 1) * w]
        return out.tobytes()
    rows = []
    for y in range(h):
        row = src[y * w:(y + 1) * w]
        if fill == "mirror":
            left, right = row[:b], row[w - b:]
            left.reverse()
            right.reverse()
        else:
            left, right = array("I", row[:1] * b), array("I", row[w - 1:] * b)
        rows.append(left + row + right)
    if fill == "mirror":
        top, bottom = rows[:b][::-1], rows[h - b:][::-1]
    else:
        top, bottom = [rows[0]] * b, [rows[-1]] * b
    out = array("I")
    for r in top + rows + bottom:
        out.extend(r)
    return out.tobytes()


def mark_rects(p: Plan) -> List[Tuple[int, int, int, int]]:
    """トンボの線の四角（x, y, 幅, 高さ）。どれも塗り足しの外の余白の中だけ。"""
    if p.m == 0:
        return []
    t, m, b = p.t, p.m, p.b
    xs = (m + b, m + b + p.w)                     # 仕上がりの左右
    ys = (m + b, m + b + p.h)
    bx = (m, m + 2 * b + p.w)                     # 塗り足しの左右（外トンボ）
    by = (m, m + 2 * b + p.h)
    out = []
    for side_x in (0, 1):
        hx0, hx1 = (0, m) if side_x == 0 else (bx[1], p.W)
        for side_y in (0, 1):
            vy0, vy1 = (0, m) if side_y == 0 else (by[1], p.H)
            for y in (ys[side_y], by[side_y]):            # 横の線：内トンボ・外トンボ
                out.append((hx0, y - t // 2, hx1 - hx0, t))
            for x in (xs[side_x], bx[side_x]):            # 縦の線
                out.append((x - t // 2, vy0, t, vy1 - vy0))
    cx, cy = p.W // 2, p.H // 2
    c = mm_px(CENTER_MM, p.dpi)
    for y0, y1 in ((0, m), (by[1], p.H)):                 # 上と下のセンタートンボ
        out.append((cx - t // 2, y0, t, y1 - y0))
        out.append((cx - c, (y0 + y1) // 2 - t // 2, 2 * c, t))
    for x0, x1 in ((0, m), (bx[1], p.W)):                 # 左と右
        out.append((x0, cy - t // 2, x1 - x0, t))
        out.append(((x0 + x1) // 2 - t // 2, cy - c, t, 2 * c))
    return out


def white_share(px: bytes, W: int, H: int, box: Tuple[int, int, int, int]) -> float:
    """box の外側（塗り足しの帯）のうち、純白の画素の割合。RGB 8 ビット。"""
    x, y, w, h = box
    total = white = 0
    for yy in range(H):
        row = px[yy * W * 3:(yy + 1) * W * 3]
        inside = y <= yy < y + h
        for xx in range(W):
            if inside and x <= xx < x + w:
                continue
            total += 1
            white += row[xx * 3:xx * 3 + 3] == b"\xff\xff\xff"
    return white / total if total else 0.0


def naive_scale(w: int, h: int, b: int, inset: int) -> Tuple[float, float, float]:
    """失敗 2：絵ごと（w+2b）×（h+2b）に拡大したとき。（横の倍率, 縦の倍率, 仕上がりから inset px 内の印が、切ったあと何 px 内になるか）。"""
    sx, sy = (w + 2 * b) / w, (h + 2 * b) / h
    return sx, sy, inset * sx - b


def describe(p: Plan, fill: str, marks: str) -> List[str]:
    return [f"仕上がり {p.w}×{p.h}px（{px_mm(p.w, p.dpi):.1f}×{px_mm(p.h, p.dpi):.1f}mm・{p.dpi}dpi）",
            f"塗り足し {p.b}px（{px_mm(p.b, p.dpi):.2f}mm）・{FILLS[fill]}",
            f"{MARKS[marks]}" + (f"・余白 {p.m}px・線 {p.t}px" if p.m else ""),
            f"新しい画像 {p.W}×{p.H}px（{px_mm(p.W, p.dpi):.1f}×{px_mm(p.H, p.dpi):.1f}mm）"]
