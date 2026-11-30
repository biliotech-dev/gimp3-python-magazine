# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-31：参照用の画像を小さく置いて見る（別ウィンドウにはならない。GIMP なしで動く）。

- 手元の PNG を、決めた一辺までに縮小して、画像の四隅のどれかに置く
- 別ウィンドウは開かない。ネットからは取らない
"""
from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import List, Optional, Tuple

from . import pngio
from . import selectai as S

MAX_BYTES = 1_000_000
MAX_PIXELS = 1_000_000
MAX_SIDE = 200
MIN_SIDE = 16
CORNERS = {"tl": "左上", "tr": "右上", "bl": "左下", "br": "右下"}
NOTE = ("結果は目安です。このツールは別ウィンドウを開きません。"
        "手元の画像を小さくして、四隅のどれかに置いただけです。"
        "最後は、自分の目で確かめてください")

Point = Tuple[int, int]


class RefPlaceError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise RefPlaceError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise RefPlaceError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def check_side(side: int) -> int:
    s = int(side)
    if s < MIN_SIDE or s > MAX_SIDE:
        raise RefPlaceError(f"置く大きさは {MIN_SIDE}〜{MAX_SIDE} 画素にしてください")
    return s


def parse_corner(name: str) -> str:
    s = (name or "").strip()
    if s in CORNERS:
        return s
    inv = {v: k for k, v in CORNERS.items()}
    if s in inv:
        return inv[s]
    raise RefPlaceError("置く場所は、左上・右上・左下・右下のどれかにしてください")


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_window() -> None:
    raise RefPlaceError("このツールは、別ウィンドウにはなりません。小さくして、四隅のどれかに置きます")


def naive_window(opened: List[str]) -> None:
    """失敗の見本：別ウィンドウを開こうとする（実際には開かない）。"""
    opened.append("window")


def _rgba_from_png(raw: bytes) -> Tuple[bytes, int, int]:
    w, h, ch, rows = pngio.read(raw, max_pixels=MAX_PIXELS)
    if ch == 4:
        return b"".join(rows), w, h
    rgba = pngio.to_rgba(w, ch, rows)
    out = bytearray()
    for row in rgba:
        for r, g, b, a in row:
            out.extend((r, g, b, a))
    return bytes(out), w, h


def read_local_png(path: str) -> Tuple[bytes, int, int]:
    p = Path(path)
    try:
        st = os.lstat(p)
    except OSError:
        raise RefPlaceError("参照のファイルは、リンクではない、ふつうの PNG を選んでください") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise RefPlaceError("参照のファイルは、リンクではない、ふつうの PNG を選んでください")
    if st.st_size > MAX_BYTES:
        raise RefPlaceError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    if p.suffix.lower() != ".png":
        raise RefPlaceError("参照は PNG にしてください")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(p, flags)
    except OSError:
        raise RefPlaceError("参照のファイルは、リンクではない、ふつうの PNG を選んでください") from None
    try:
        raw = b""
        while True:
            buf = os.read(fd, 65536)
            if not buf:
                break
            raw += buf
            if len(raw) > MAX_BYTES:
                raise RefPlaceError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    finally:
        os.close(fd)
    try:
        data, w, h = _rgba_from_png(raw)
    except Exception:
        raise RefPlaceError("参照の PNG を読めませんでした") from None
    check_size(w, h)
    return data, w, h


def scale_down(data: bytes, w: int, h: int, max_side: int) -> Tuple[bytes, int, int]:
    check_size(w, h)
    side = check_side(max_side)
    if max(w, h) <= side:
        return data, w, h
    if w >= h:
        nw, nh = side, max(1, int(round(h * side / w)))
    else:
        nh, nw = side, max(1, int(round(w * side / h)))
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = min(h - 1, y * h // nh)
        for x in range(nw):
            sx = min(w - 1, x * w // nw)
            i = (y * nw + x) * 4
            j = (sy * w + sx) * 4
            out[i:i + 4] = data[j:j + 4]
    return bytes(out), nw, nh


def place_offset(img_w: int, img_h: int, rw: int, rh: int, corner: str) -> Point:
    check_size(img_w, img_h)
    check_size(rw, rh)
    c = parse_corner(corner)
    if c == "tl":
        return 0, 0
    if c == "tr":
        return max(0, img_w - rw), 0
    if c == "bl":
        return 0, max(0, img_h - rh)
    return max(0, img_w - rw), max(0, img_h - rh)


def needed_canvas(img_w: int, img_h: int, ox: int, oy: int, rw: int, rh: int) -> Tuple[int, int]:
    return max(img_w, ox + rw), max(img_h, oy + rh)


def describe(w: int, h: int, side: int, corner: str) -> str:
    return (f"参照を {w}×{h} に縮小し、{CORNERS[parse_corner(corner)]}に置きます"
            f"（一辺 {side} まで。別ウィンドウにはならない）")
