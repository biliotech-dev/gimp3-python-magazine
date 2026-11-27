# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-40：写真コラージュのテンプレート（決まった枠に、写真をはめる。GIMP なしで動く部分）。

- 枠の形は、ここに書いた 4 つだけ（外からテンプレートを読まない）
- 枠と枠のすき間・外の余白は、どこでも同じ画素数にする（割り切れない分は、左や上の枠から 1 画素ずつ配る）
- はめかたは「枠いっぱい（はみ出す分は真ん中で切る）」と「全部見せる（すき間は地の色）」
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from . import safety

Box = Tuple[int, int, int, int]

# 名前 → （列の数, 行の数, [(列, 行, 列の幅, 行の高さ), ...]）。枠の番号は、この順
TEMPLATES: Dict[str, Tuple[int, int, List[Tuple[int, int, int, int]]]] = {
    "grid4": (2, 2, [(0, 0, 1, 1), (1, 0, 1, 1), (0, 1, 1, 1), (1, 1, 1, 1)]),
    "big_left": (3, 2, [(0, 0, 2, 2), (2, 0, 1, 1), (2, 1, 1, 1)]),
    "big_top": (3, 3, [(0, 0, 3, 2), (0, 2, 1, 1), (1, 2, 1, 1), (2, 2, 1, 1)]),
    "strip3": (3, 1, [(0, 0, 1, 1), (1, 0, 1, 1), (2, 0, 1, 1)]),
}
TEMPLATE_TEXT = {"grid4": "田の字（4 枠）", "big_left": "左に大きく 1 枚・右に 2 枚（3 枠）",
                 "big_top": "上に大きく 1 枚・下に 3 枚（4 枠）", "strip3": "縦長を 3 枚横に（3 枠）"}
MIN_CELL = 32
MAX_GAP = 400


class CollageError(ValueError):
    """コラージュの設定が決まりに合わないときのエラー。"""


def _spans(total: int, n: int, gap: int) -> List[Tuple[int, int]]:
    """total の長さを、gap をはさんで n 個に分けた（始まり, 長さ）。割り切れない分は前から 1 ずつ。"""
    room = total - gap * (n - 1)
    base, extra = divmod(room, n)
    out, pos = [], 0
    for i in range(n):
        size = base + (1 if i < extra else 0)
        out.append((pos, size))
        pos += size + gap
    return out


def cells(template: str, width: int, height: int, gap: int, margin: int) -> List[Box]:
    """枠の（x, y, 幅, 高さ）の一覧。"""
    if template not in TEMPLATES:
        raise CollageError(f"テンプレート「{template}」はありません（{'・'.join(TEMPLATES)}）")
    for what, v, lo, hi in (("幅", width, 64, 10000), ("高さ", height, 64, 10000),
                            ("すき間", gap, 0, MAX_GAP), ("外の余白", margin, 0, MAX_GAP)):
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise CollageError(f"{what}は {lo}〜{hi} の整数で書いてください（いま {v}）")
    try:
        safety.check_image_size(width, height)
    except safety.ImageTooLargeError as e:
        raise CollageError(f"コラージュが大きすぎます（{e}）") from None
    cols, rows, spec = TEMPLATES[template]
    xs = _spans(width - 2 * margin, cols, gap)
    ys = _spans(height - 2 * margin, rows, gap)
    if min(s for _, s in xs) < MIN_CELL or min(s for _, s in ys) < MIN_CELL:
        raise CollageError(f"すき間か余白が大きすぎて、枠が {MIN_CELL} 画素より小さくなります")
    out = []
    for c, r, cw, rh in spec:
        x0, y0 = xs[c][0], ys[r][0]
        x1 = xs[c + cw - 1][0] + xs[c + cw - 1][1]
        y1 = ys[r + rh - 1][0] + ys[r + rh - 1][1]
        out.append((margin + x0, margin + y0, x1 - x0, y1 - y0))
    return out


def place(photo_w: int, photo_h: int, box: Box, how: str) -> Tuple[int, int, int, int]:
    """写真を、縦横比のまま拡大・縮小した（x, y, 幅, 高さ）。cover は枠いっぱい（はみ出す）、contain は全部見せる。"""
    if photo_w <= 0 or photo_h <= 0:
        raise CollageError("写真の大きさが読めません")
    bx, by, bw, bh = box
    if how == "cover":
        s = max(bw / photo_w, bh / photo_h)
    elif how == "contain":
        s = min(bw / photo_w, bh / photo_h)
    else:
        raise CollageError(f"はめかた「{how}」はありません（cover・contain）")
    w = max(1, math.ceil(photo_w * s - 1e-9)) if how == "cover" else max(1, round(photo_w * s))
    h = max(1, math.ceil(photo_h * s - 1e-9)) if how == "cover" else max(1, round(photo_h * s))
    if how == "cover":
        w, h = max(w, bw), max(h, bh)
    else:
        w, h = min(w, bw), min(h, bh)
    return bx + (bw - w) // 2, by + (bh - h) // 2, w, h


def assign(photos: Sequence[str], n: int) -> Tuple[List[str], List[str], int]:
    """（枠に入れる写真, 入らなかった写真, 写真のない枠の数）。名前の順に前から入れる。"""
    used = list(photos[:n])
    return used, list(photos[n:]), n - len(used)


def gaps_of(boxes: Sequence[Box], width: int, height: int) -> Dict[str, List[int]]:
    """確かめ用：外の余白（左・上・右・下）と、となり合う枠のすき間の一覧。"""
    left = min(b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    right = width - max(b[0] + b[2] for b in boxes)
    bottom = height - max(b[1] + b[3] for b in boxes)
    inner = set()
    for a in boxes:
        right_d = [b[0] - (a[0] + a[2]) for b in boxes
                   if b is not a and b[0] >= a[0] + a[2] and not (b[1] >= a[1] + a[3] or a[1] >= b[1] + b[3])]
        down_d = [b[1] - (a[1] + a[3]) for b in boxes
                  if b is not a and b[1] >= a[1] + a[3] and not (b[0] >= a[0] + a[2] or a[0] >= b[0] + b[2])]
        inner.update(min(d) for d in (right_d, down_d) if d)
    return {"outer": [left, top, right, bottom], "inner": sorted(inner)}


MAX_TOTAL_PIXELS = safety.MAX_PIXELS     # 写真の画素の合計の上限（1 億画素。3-24 と同じ考え。GIMP は 1 画素に 4 バイト以上使う）


def check_total(sizes: Sequence[Tuple[int, int]], limit: int = MAX_TOTAL_PIXELS) -> int:
    """はめる写真の画素の合計を返す。上限を超えれば、読みこむ前に断る。"""
    total = sum(w * h for w, h in sizes)
    if total > limit:
        raise CollageError(f"写真の画素の合計が多すぎます（{len(sizes)} 枚で {total:,} 画素。{limit:,} 画素まで）。"
                           "枚数を減らすか、縮めた写真を使ってください")
    return total


def jpeg_orientation(data: bytes) -> int:
    """JPEG の EXIF の向き（1〜8）。読めなければ 1（そのまま）。APP1 の Exif の IFD0 の 0x0112 だけを見る。"""
    if data[:2] != b"\xff\xd8":
        return 1
    i, n = 2, len(data)
    while i + 4 <= n and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):                  # 終わりか、画素のデータが始まった
            break
        size = int.from_bytes(data[i + 2:i + 4], "big")
        if size < 2:
            break
        seg = data[i + 4:i + 2 + size]
        if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
            return _tiff_orientation(seg[6:])
        i += 2 + size
    return 1


def _tiff_orientation(t: bytes) -> int:
    if t[:4] == b"II*\x00":
        e = "little"
    elif t[:4] == b"MM\x00*":
        e = "big"
    else:
        return 1
    off = int.from_bytes(t[4:8], e)
    if off + 2 > len(t):
        return 1
    count = min(int.from_bytes(t[off:off + 2], e), 512)
    for k in range(count):
        p = off + 2 + 12 * k
        if p + 12 > len(t):
            break
        if int.from_bytes(t[p:p + 2], e) == 0x0112 and int.from_bytes(t[p + 2:p + 4], e) == 3:
            v = int.from_bytes(t[p + 8:p + 10], e)
            return v if 1 <= v <= 8 else 1
    return 1


def size_ok(loaded: Tuple[int, int], header: Tuple[int, int], orientation: int = 1) -> bool:
    """GIMP が読んだ大きさが、ファイルの頭の大きさと合うか。EXIF の向きが 5〜8（縦横が入れかわる回転）なら、縦横を入れかえた大きさも合うとみる。"""
    loaded, header = tuple(loaded), tuple(header)
    return loaded == header or (orientation in (5, 6, 7, 8) and loaded == header[::-1])
