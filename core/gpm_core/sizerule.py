# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-24：決めた規則でサイズごとに置き直す（自動の切り抜きモデルは使わない。GIMP なしで動く）。

- 元の縦横比は保つ。足りないところは透明の余白。はみ出すときは収まる大きさに縮小する
- 寄せかたは 中央／上／下／左／右
- 自動の切り抜きモデルも、足りない部分を描き足すモデルも使わない
"""
from __future__ import annotations

from typing import Optional, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_SIDE = 4000
ANCHORS = {
    "center": "中央",
    "top": "上",
    "bottom": "下",
    "left": "左",
    "right": "右",
}

NOTE = ("結果は目安です。このツールは自動の切り抜きモデルを動かしていません。"
        "決めた大きさの枠に、縦横比を保って置き、足りないところは余白にしただけです。"
        "最後は、自分の目で確かめてください")


class SizeRuleError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise SizeRuleError("幅と高さは 1 画素以上にしてください")
    if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise SizeRuleError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE} まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    """自動の切り抜きモデルや、描き足しのモデルは使わない。"""
    S.refuse_real_model(path)


def refuse_generate() -> None:
    raise SizeRuleError("このツールは、足りない部分を描き足したり、自動で切り抜いたりしません。枠に収めて、余白を残します")


def parse_anchor(name: str) -> str:
    s = (name or "").strip()
    if s in ANCHORS:
        return s
    inv = {v: k for k, v in ANCHORS.items()}
    if s in inv:
        return inv[s]
    raise SizeRuleError("寄せかたは、中央・上・下・左・右のどれかにしてください")


def box(src_w: int, src_h: int, dst_w: int, dst_h: int, anchor: str) -> Tuple[int, int, int, int]:
    """元の絵を、縦横比を保って枠に収めたときの (x, y, 幅, 高さ)。"""
    src_w, src_h = check_size(src_w, src_h)
    dst_w, dst_h = check_size(dst_w, dst_h)
    a = parse_anchor(anchor)
    scale = min(dst_w / src_w, dst_h / src_h)
    tw, th = max(1, int(src_w * scale)), max(1, int(src_h * scale))
    if a in ("left", "right"):
        x = 0 if a == "left" else dst_w - tw
        y = (dst_h - th) // 2
    elif a in ("top", "bottom"):
        x = (dst_w - tw) // 2
        y = 0 if a == "top" else dst_h - th
    else:
        x, y = (dst_w - tw) // 2, (dst_h - th) // 2
    return x, y, tw, th


def _scale_nn(data: bytes, sw: int, sh: int, tw: int, th: int) -> bytes:
    """最近傍で縮小・拡大する（モデルは使わない）。"""
    out = bytearray(tw * th * 4)
    for y in range(th):
        sy = min(sh - 1, y * sh // th)
        for x in range(tw):
            sx = min(sw - 1, x * sw // tw)
            i, j = (sy * sw + sx) * 4, (y * tw + x) * 4
            out[j:j + 4] = data[i:i + 4]
    return bytes(out)


def place(data: bytes, sw: int, sh: int, dw: int, dh: int, anchor: str) -> bytes:
    x, y, tw, th = box(sw, sh, dw, dh, anchor)
    scaled = _scale_nn(data, sw, sh, tw, th)
    out = bytearray(dw * dh * 4)  # 透明
    for row in range(th):
        src = row * tw * 4
        dst = ((y + row) * dw + x) * 4
        out[dst:dst + tw * 4] = scaled[src:src + tw * 4]
    return bytes(out)


def naive_stretch(data: bytes, sw: int, sh: int, dw: int, dh: int) -> bytes:
    """失敗の見本：縦横比を無視して枠いっぱいに伸ばす。"""
    return _scale_nn(data, sw, sh, dw, dh)


def describe(sw: int, sh: int, dw: int, dh: int, anchor: str) -> str:
    x, y, tw, th = box(sw, sh, dw, dh, anchor)
    return (f"{sw}×{sh} を {dw}×{dh} の枠へ、{ANCHORS[parse_anchor(anchor)]}に置く"
            f"（位置 {x},{y}、大きさ {tw}×{th}。自動では切り抜かない）")
