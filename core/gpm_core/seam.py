# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""コンテンツに応じて縮める（core.seam）。ステップ3-6。シーム・カービング（Avidan・Shamir 2007）。

縦の「目立たない筋」（シーム。上から下まで、1 行に 1 画素ずつ、となりの列へ斜めにも進める）を
見つけて抜く、をくり返して幅を縮める。高さは、縦横を入れかえて同じことをする。

- 目立つかどうか（エネルギー）は、となりとの明るさの差の大きさ
- 「守るところ」のマスク（選択範囲）は、エネルギーに大きな値を足す。マスクも、画像と同じ筋を抜く
- AI ではない手元の計算。GIMP なしで動き、ネットにはつながらない
- 計算の量に上限（画素の数 × 抜く本数）。大きすぎれば、先に縮めてもらう（T10）
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

MAX_WORK = 120_000_000          # 幅×高さ×抜く本数の上限（Linux の測定で 600 万がおよそ 1 秒。上限でおよそ 20 秒）
MAX_SHRINK = 0.5                # 半分より小さくはしない
PROTECT = 1_000_000.0           # 守るところのエネルギーに足す値


class SeamError(ValueError):
    pass


def plan(w: int, h: int, new_w: int, new_h: int) -> Tuple[int, int]:
    """抜く本数（縦の筋, 横の筋）。広げる・半分より小さく・計算が多すぎるときは断る。"""
    for a, b, name in ((w, new_w, "幅"), (h, new_h, "高さ")):
        if isinstance(b, bool) or not isinstance(b, int):
            raise SeamError(f"{name}は整数にしてください")
        if b > a:
            raise SeamError(f"{name}を広げることはできません（縮めるだけです）")
        if b < a * MAX_SHRINK:
            raise SeamError(f"{name}は半分（{-(-a // 2)}px）までしか縮めません")
    cols, rows = w - new_w, h - new_h
    work = w * h * cols + new_w * h * rows
    if work > MAX_WORK:
        raise SeamError(f"計算が多すぎます（{work:,}）。先に「画像の拡大・縮小」で小さくしてから使ってください")
    return cols, rows


def to_rows(data: bytes, w: int, h: int, ch: int = 4) -> List[List[int]]:
    """画素を、行ごとの「1 画素 = 1 つの整数」にする（筋を抜きやすくするため）。"""
    if len(data) != w * h * ch:
        raise SeamError("画素の数が大きさと合いません")
    return [[int.from_bytes(data[(y * w + x) * ch:(y * w + x + 1) * ch], "big") for x in range(w)] for y in range(h)]


def from_rows(rows: Sequence[Sequence[int]], ch: int = 4) -> bytes:
    return b"".join(v.to_bytes(ch, "big") for row in rows for v in row)


def luminance(rows, ch: int = 4) -> List[List[float]]:
    sh = 8 * (ch - 3)
    return [[0.299 * ((v >> (sh + 16)) & 255) + 0.587 * ((v >> (sh + 8)) & 255) + 0.114 * ((v >> sh) & 255)
             for v in row] for row in rows]


def energy(lum: Sequence[Sequence[float]]) -> List[List[float]]:
    """左右の差と上下の差の大きさの和（端は、ある方だけ）。"""
    h, w = len(lum), len(lum[0])
    out = []
    for y in range(h):
        up, row, dn = lum[y - 1 if y else y], lum[y], lum[y + 1 if y < h - 1 else y]
        out.append([abs(row[x + 1 if x < w - 1 else x] - row[x - 1 if x else x]) + abs(dn[x] - up[x])
                    for x in range(w)])
    return out


def find_seam(e: Sequence[Sequence[float]]) -> List[int]:
    """上から下まで、エネルギーの合計がいちばん小さい縦の筋（各行の x）。"""
    h, w = len(e), len(e[0])
    cost = list(e[0])
    back = []
    for y in range(1, h):
        row, prev = e[y], cost
        cost, b = [0.0] * w, [0] * w
        for x in range(w):
            k = x
            if x and prev[x - 1] < prev[k]:
                k = x - 1
            if x < w - 1 and prev[x + 1] < prev[k]:
                k = x + 1
            cost[x], b[x] = row[x] + prev[k], k
        back.append(b)
    x = min(range(w), key=cost.__getitem__)
    seam = [x]
    for b in reversed(back):
        x = b[x]
        seam.append(x)
    seam.reverse()
    return seam


def remove(rows: List[list], seam: Sequence[int]) -> None:
    for row, x in zip(rows, seam):
        del row[x]


def transpose(rows):
    return [list(r) for r in zip(*rows)]


def carve_width(rows: List[List[int]], n: int, protect: Optional[List[List[int]]] = None, ch: int = 4,
                carve_mask: bool = True) -> Tuple[List[List[int]], Optional[List[List[int]]]]:
    """縦の筋を n 本抜く。protect は 0〜255（128 以上を守る）。carve_mask=False は失敗の見本。"""
    rows = [list(r) for r in rows]
    mask = [list(r) for r in protect] if protect is not None else None
    lum = luminance(rows, ch)
    for _ in range(n):
        e = energy(lum)
        if mask is not None:
            for er, mr in zip(e, mask):
                for x in range(len(er)):
                    if x < len(mr) and mr[x] >= 128:
                        er[x] += PROTECT
        seam = find_seam(e)
        remove(rows, seam)
        remove(lum, seam)
        if mask is not None and carve_mask:
            remove(mask, seam)
    return rows, mask


def carve(data: bytes, w: int, h: int, new_w: int, new_h: int, protect: Optional[bytes] = None,
          ch: int = 4, carve_mask: bool = True) -> bytes:
    """幅を new_w、高さを new_h まで縮めた画素を返す（幅が先、高さが後）。"""
    cols, nrows = plan(w, h, new_w, new_h)
    if protect is not None and len(protect) != w * h:
        raise SeamError("守るところのマスクの大きさが、画像と合いません")
    rows = to_rows(data, w, h, ch)
    mask = [list(protect[y * w:(y + 1) * w]) for y in range(h)] if protect is not None else None
    rows, mask = carve_width(rows, cols, mask, ch, carve_mask)
    if nrows:
        rows, mask = carve_width(transpose(rows), nrows, transpose(mask) if mask is not None else None, ch,
                                 carve_mask)
        rows = transpose(rows)
    return from_rows(rows, ch)


def dark_span(data: bytes, w: int, h: int, y: int, limit: int = 100, ch: int = 4) -> int:
    """y 行目で、暗い（明るさ limit より下）画素の数。丸の幅を測るのに使う。"""
    n = 0
    for x in range(w):
        p = (y * w + x) * ch
        if 0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2] < limit:
            n += 1
    return n


def dark_box(data: bytes, w: int, h: int, limit: int = 100, ch: int = 4) -> dict:
    """暗い画素を外から囲む四角と、いちばん高い列・いちばん広い行。決まった 1 列だけを測ると、
    真ん中が 1 列ずれただけで 101px の丸が 99px に見えた（3-6 の最初のテスト）。"""
    cols, rows = [0] * w, [0] * h
    for y in range(h):
        for x in range(w):
            p = (y * w + x) * ch
            if 0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2] < limit:
                cols[x] += 1
                rows[y] += 1
    xs = [x for x in range(w) if cols[x]]
    ys = [y for y in range(h) if rows[y]]
    if not xs:
        return {"left": 0, "top": 0, "width": 0, "height": 0, "tallest": 0, "tallest_x": 0, "widest": 0, "widest_y": 0}
    tx = max(range(w), key=cols.__getitem__)
    wy = max(range(h), key=rows.__getitem__)
    return {"left": xs[0], "top": ys[0], "width": xs[-1] - xs[0] + 1, "height": ys[-1] - ys[0] + 1,
            "tallest": cols[tx], "tallest_x": tx, "widest": rows[wy], "widest_y": wy}


def box_text(b: dict) -> str:
    return (f"囲む四角 {b['width']}×{b['height']}（左上 {b['left']}, {b['top']}）、"
            f"いちばん高い列 x={b['tallest_x']} の {b['tallest']}px、いちばん広い行 y={b['widest_y']} の {b['widest']}px")
