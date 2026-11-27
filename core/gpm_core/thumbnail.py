# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""YouTube のサムネイルの型（core.text・core.ai_runner の続き、ステップ3-51）。標準ライブラリだけで動く。

人物は「もう切り抜いた PNG」を使う（切り抜きはステップ3-4。ここでは AI を呼ばない）。
文字の大きさは枠に収まる大きさを探し、縁取りの太さは文字の大きさに合わせる。
人物は高さで合わせて、右下に置く。GIMP は使わない。
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from . import contrast, textfit, text

SIZES = {
    "4k": ("3840×2160（YouTube ヘルプのおすすめ）", 3840, 2160),
    "fhd": ("1920×1080", 1920, 1080),
    "hd": ("1280×720", 1280, 720),
}
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
FORMATS = {"png": ".png", "jpeg": ".jpg"}
MIN_W = 640                   # YouTube ヘルプの「最小幅」
MOBILE_MB, PC_MB = 2, 50      # YouTube ヘルプのファイルの大きさの上限（スマホ・パソコン）
LINE_CHARS = 14               # 1 行の文字数の上限（多いと小さくなって読めない）
TEXT_SHARE = 0.60             # 文字を置く左側の幅の割合
PERSON_H = 0.94               # 人物の高さの割合
PERSON_W = 0.50               # 人物の幅の上限の割合
OUTLINE = 0.10                # 縁取りの太さ＝文字の大きさ × これ
NAIVE_OUTLINE = 8             # 失敗例：縁取りを 8px に決め打ち
NAIVE_SIZE = 200              # 失敗例：文字を 200px に決め打ち
NAIVE_PERSON = 0.45           # 失敗例：人物を「幅の 45%」で合わせる
VIEW_W = 320                  # 小さく出たときの見え方を、この幅に縮めてまねる
CUT_MIN = 0.05                # 透明な所がこれより少なければ「切り抜いていない」
LINE_GAP = 1.25               # 行の高さ＝文字の大きさ × これ


class ThumbError(ValueError):
    pass


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


def size_of(key: str) -> Tuple[int, int]:
    if key not in SIZES:
        raise ThumbError("大きさの選び方がちがいます")
    return SIZES[key][1], SIZES[key][2]


def check_title(line1, line2) -> List[str]:
    lines = [text.check_user_text("1 行目", line1, LINE_CHARS)]
    line2 = text.check_user_text("2 行目", line2, LINE_CHARS, allow_empty=True)
    if line2.strip():
        lines.append(line2)
    if not lines[0].strip():
        raise ThumbError("1 行目が空白だけです")
    return lines


def check_colors(*colors: str) -> List[str]:
    return [text.check_color(c) for c in colors]


def margin(W: int, H: int) -> int:
    return round(H * 0.04)


def text_box(W: int, H: int) -> Box:
    m = margin(W, H)
    return Box(m, m, round(W * TEXT_SHARE) - m, H - 2 * m)


def person_box(pw: int, ph: int, W: int, H: int) -> Box:
    """人物を高さで合わせて、右下に置く（幅が広すぎれば幅で抑える）。"""
    if pw <= 0 or ph <= 0:
        raise ThumbError("人物の画像が空です")
    s = min(H * PERSON_H / ph, W * PERSON_W / pw)
    w, h = max(1, round(pw * s)), max(1, round(ph * s))
    return Box(W - margin(W, H) - w, H - h, w, h)


def naive_person_box(pw: int, ph: int, W: int, H: int) -> Box:
    """失敗例：幅だけで合わせる（縦長の写真だと、上下がはみ出す）。"""
    s = W * NAIVE_PERSON / pw
    w, h = round(pw * s), round(ph * s)
    return Box(W - w, H - h, w, h)


def outline_px(size: int) -> int:
    return max(2, round(size * OUTLINE))


def fits(lines: Sequence[str], size: int, box: Box, measure: Callable[[str, int], float]) -> bool:
    t = outline_px(size)
    width_ok = all(measure(s, size) + 2 * t <= box.w for s in lines)
    return width_ok and len(lines) * size * LINE_GAP + 2 * t <= box.h


def fit_size(lines: Sequence[str], box: Box, measure: Callable[[str, int], float]) -> Optional[int]:
    hi = max(textfit.MIN_SIZE, min(textfit.MAX_SIZE, box.h // max(1, len(lines))))
    best, _ = textfit.search(lambda s: fits(lines, s, box, measure), textfit.MIN_SIZE, hi)
    return best


def view_px(px: float, W: int) -> float:
    """幅 VIEW_W に縮めたときの太さ（px）。"""
    return px * VIEW_W / W


def png_size(head: bytes) -> Tuple[int, int]:
    """PNG の頭の 24 バイトから幅と高さを読む（開く前に、大きすぎないかを確かめるため）。"""
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ThumbError("人物の画像は PNG（透明つき）にしてください")
    return struct.unpack(">II", head[16:24])


def cut_share(alpha: bytes) -> float:
    """透明（不透明度が半分より下）な画素の割合。"""
    if not alpha:
        return 0.0
    return sum(1 for a in alpha if a < 128) / len(alpha)


def check_cut(alpha: bytes) -> float:
    share = cut_share(alpha)
    if share < CUT_MIN:
        raise ThumbError(f"人物の画像に背景が残っています（透明な所が {share * 100:.0f}%）。"
                         "ステップ3-4 で切り抜いて、PNG で保存したものを使ってください")
    return share


def size_notes(n_bytes: int) -> List[str]:
    mb = n_bytes / 1024 / 1024
    head = f"ファイルの大きさ {mb:.2f}MB："
    if mb <= MOBILE_MB:
        return [head + f"スマホからもパソコンからも上げられる大きさです（上限 {MOBILE_MB}MB・{PC_MB}MB）"]
    if mb <= PC_MB:
        return [head + f"スマホの上限 {MOBILE_MB}MB を超えています。パソコンから上げるか、JPEG にしてください"]
    return [head + f"パソコンの上限 {PC_MB}MB も超えています。小さい大きさか JPEG にしてください"]


def plan(W: int, H: int, lines: Sequence[str], size: Optional[int], person: Box, fg: str, edge: str) -> List[str]:
    if size is None:
        raise ThumbError("文字が長すぎて、左の枠に収まりません。短くしてください")
    t = outline_px(size)
    out = [f"大きさ {W}×{H}（16:9）",
           f"文字 {len(lines)} 行・{size}px・縁取り {t}px（幅 {VIEW_W} に縮めると {view_px(t, W):.1f}px）",
           f"人物 {person.w}×{person.h}・位置 ({person.x}, {person.y})"]
    r = contrast.ratio(contrast.check_color(fg, "文字の色"), contrast.check_color(edge, "縁取りの色"))
    if r < 3.0:
        out.append(f"文字と縁取りの色が近すぎます（コントラスト比 {contrast.shown(r)}）。縁取りが見えません")
    return out
