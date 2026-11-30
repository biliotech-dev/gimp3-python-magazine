# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""アクリルキーホルダーの白版とカットライン（core.export の続き、ステップ3-54）。標準ライブラリだけで動く。

背景が透明な絵から、次の 3 つを作る。
- 白版：不透明な所（アルファが半分以上）を、少し内側に縮めたもの
- カットの形：不透明な所（選べば、うすい影・ぼかしも）を外へ広げ、くぼみの角を丸め、中の穴をふさぎ、
  金具の穴の出っぱりを足したもの
- カットライン：カットの形のふちの線
形は 1 行ずつ Python の整数（ビットの並び）で持つ。x 番目のビットが x 列目の画素。GIMP は使わない。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isqrt
from typing import Dict, List, Optional, Tuple

from .safety import check_image_size

MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
HOLES = {"top": "上のまんなかに金具の穴", "none": "穴なし（あとで自分でつける）"}
SOFTS = {"exclude": "うすい影・ぼかしはカットの形に入れない（不透明な絵に合わせる）",
         "include": "うすい影・ぼかしもカットの形に入れる"}
DPI = (72, 1200, 350)
OFFSET_MM = (1.0, 5.0, 2.0)      # 絵からカットラインまで（範囲と最初の値）
CHOKE_MM = (0.0, 0.5, 0.1)       # 白版を絵より内側に縮める幅
HOLE_MM = 3.0                    # 金具の穴の直径
RING_MM = 2.0                    # 穴のまわりのアクリルの幅（外径は 3＋2×2＝7mm）
LINE_MM = 0.2                    # カットラインの線の太さ（画面で見るための線。私が決めた値）
MARGIN_MM = 1.0                  # できあがりの画像の、カットの形のまわりの余白
ALPHA_MIN = 128                  # これより不透明な画素を「絵」とみなす
EDGE_PX = 2                      # 不透明な絵からこの幅までの半透明は、ふちのなめらかさ（影・ぼかしとはみなさない）
ROUND_MM = 1.0                   # くぼみの角を丸める半径（あいだが 2mm より細いすき間は、つながる）


class AcrylicError(ValueError):
    pass


def mm_px(mm: float, dpi: float) -> int:
    return round(mm * dpi / 25.4)


def px_mm(px: float, dpi: float) -> float:
    return px * 25.4 / dpi


def _num(where: str, v, rng) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not rng[0] <= v <= rng[1]:
        raise AcrylicError(f"{where}は {rng[0]:g}〜{rng[1]:g} にしてください（いまは {v}）")
    return v


# ---- 形（1 行ずつの整数）のツール ----

def mask(px: bytes, w: int, h: int, alpha_min: int = ALPHA_MIN) -> List[int]:
    """RGBA の画素から、アルファが alpha_min 以上の所を 1 にした形。"""
    if len(px) != w * h * 4:
        raise AcrylicError("画素の数が合いません")
    table = bytes(49 if a >= alpha_min else 48 for a in range(256))      # "1" と "0"
    a = px[3::4]
    return [int(a[y * w:(y + 1) * w].translate(table)[::-1], 2) for y in range(h)]


def count(rows: List[int]) -> int:
    return sum(bin(r).count("1") for r in rows)


def soft_count(px: bytes, alpha_min: int = ALPHA_MIN) -> int:
    """半分より透明だが、まったくの透明でもない画素（影・ぼかし・ふちのなめらかさ）の数。"""
    a = px[3::4]
    return sum(a.count(bytes((v,))) for v in range(1, alpha_min))


def dilate(rows: List[int], w: int, r: int, outside: bool = False) -> List[int]:
    """半径 r px の円で広げる。outside=True なら、画像の外を「ある」とみなす（縮めるときに使う）。"""
    if r <= 0:
        return list(rows)
    W = w + 2 * r
    full = (1 << W) - 1
    side = ((1 << r) - 1) | (((1 << r) - 1) << (w + r))
    pad = full if outside else 0
    lv = [[(row << r) | (side if outside else 0) for row in rows]]
    for _ in range(r):
        p = lv[-1]
        lv.append([(q | (q << 1) | (q >> 1)) & full for q in p])
    h = len(rows)
    out = []
    for y in range(h):
        acc = 0
        for dy in range(-r, r + 1):
            yy = y + dy
            acc |= lv[isqrt(r * r - dy * dy)][yy] if 0 <= yy < h else pad
        out.append((acc >> r) & ((1 << w) - 1))
    return out


def erode(rows: List[int], w: int, r: int) -> List[int]:
    """半径 r px の円で縮める（画像の外は「ない」とみなす）。"""
    full = (1 << w) - 1
    return [~q & full for q in dilate([~q & full for q in rows], w, r, outside=False)] if r > 0 else list(rows)


def runs(row: int) -> List[Tuple[int, int]]:
    out = []
    while row:
        lo = (row & -row).bit_length() - 1
        s = row >> lo
        n = (~s & (s + 1)).bit_length() - 1
        out.append((lo, lo + n))
        row &= ~(((1 << n) - 1) << lo)
    return out


def _label(rows: List[int], diag: bool):
    """つながった所ごとに番号をふる。返すのは行ごとの (始め, 終わり, 番号) と、番号をまとめる関数。"""
    parent: List[int] = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    k = 1 if diag else 0
    prev: List[Tuple[int, int, int]] = []
    table = []
    for row in rows:
        cur = []
        for s, e in runs(row):
            mine = None
            for ps, pe, pl in prev:
                if ps < e + k and s < pe + k:
                    if mine is None:
                        mine = find(pl)
                    else:
                        a, b = find(pl), find(mine)
                        if a != b:
                            parent[a] = b
                            mine = b
            if mine is None:
                parent.append(len(parent))
                mine = len(parent) - 1
            cur.append((s, e, mine))
        table.append(cur)
        prev = cur
    return table, find


def pieces(rows: List[int]) -> int:
    """上下左右でつながった所の数（ななめに角が触れているだけでは、つながっていない）。"""
    table, find = _label(rows, diag=False)
    return len({find(l) for row in table for _s, _e, l in row})


def holes(rows: List[int], w: int) -> List[int]:
    """形の中の穴（外とつながっていない、形のない所）だけを 1 にした形。"""
    full = (1 << w) - 1
    inv = [~q & full for q in rows]
    table, find = _label(inv, diag=True)
    h = len(rows)
    edge = set()
    for y, row in enumerate(table):
        for s, e, l in row:
            if y in (0, h - 1) or s == 0 or e == w:
                edge.add(find(l))
    out = []
    for row in table:
        q = 0
        for s, e, l in row:
            if find(l) not in edge:
                q |= ((1 << (e - s)) - 1) << s
        out.append(q)
    return out


def disc(cx: int, cy: int, rad: int, w: int, h: int) -> List[int]:
    out = [0] * h
    for y in range(max(0, cy - rad), min(h, cy + rad + 1)):
        dx = isqrt(rad * rad - (y - cy) ** 2)
        x0, x1 = max(0, cx - dx), min(w, cx + dx + 1)
        if x0 < x1:
            out[y] = ((1 << (x1 - x0)) - 1) << x0
    return out


def bbox(rows: List[int]) -> Optional[Tuple[int, int, int, int]]:
    ys = [y for y, q in enumerate(rows) if q]
    if not ys:
        return None
    acc = 0
    for q in rows:
        acc |= q
    x0 = (acc & -acc).bit_length() - 1
    return x0, ys[0], acc.bit_length() - x0, ys[-1] - ys[0] + 1


def crop(rows: List[int], x: int, y: int, w: int, h: int) -> List[int]:
    m = (1 << w) - 1
    return [(rows[yy] >> x) & m if 0 <= yy < len(rows) else 0 for yy in range(y, y + h)]


# ---- 全体 ----

@dataclass
class Result:
    dpi: int
    W: int                      # できあがりの画像の大きさ
    H: int
    ox: int                     # 元の絵を置く位置
    oy: int
    white: List[int]
    cut: List[int]
    line: List[int]
    hole: Optional[Tuple[int, int, int]]          # 穴の中心と半径（できあがりの座標）
    stats: Dict[str, int] = field(default_factory=dict)
    soft: str = "exclude"


def close(rows: List[int], w: int, r: int) -> List[int]:
    """広げてから同じだけ縮める。くぼみの角が半径 r で丸まり、2r より細いすき間がつながる。"""
    return erode(dilate(rows, w, r), w, r) if r > 0 else list(rows)


def make(px: bytes, w: int, h: int, dpi: int, offset_mm: float = OFFSET_MM[2],
         choke_mm: float = CHOKE_MM[2], hole: str = "top", soft: str = "exclude") -> Result:
    if hole not in HOLES:
        raise AcrylicError("金具の穴の選び方がちがいます")
    if soft not in SOFTS:
        raise AcrylicError("うすい影・ぼかしの扱いの選び方がちがいます")
    dpi = int(_num("解像度（dpi）", dpi, DPI))
    offset_mm = _num("カットラインまでの幅（mm）", offset_mm, OFFSET_MM)
    choke_mm = _num("白版を縮める幅（mm）", choke_mm, CHOKE_MM)
    off, choke = max(1, mm_px(offset_mm, dpi)), mm_px(choke_mm, dpi)
    hr, ring = mm_px(HOLE_MM / 2, dpi), mm_px(RING_MM, dpi)
    lw, margin = max(1, mm_px(LINE_MM, dpi)), mm_px(MARGIN_MM, dpi)
    rc = mm_px(ROUND_MM, dpi)
    pad = off + 2 * (hr + ring) + max(margin, rc) + 2
    Wp, Hp = w + 2 * pad, h + 2 * pad
    check_image_size(Wp, Hp)
    src = mask(px, w, h)
    if not any(src):
        raise AcrylicError("不透明な所がありません。背景を透明にした絵を使ってください")
    art = [0] * pad + [q << pad for q in src] + [0] * pad
    seen = [0] * pad + [q << pad for q in mask(px, w, h, alpha_min=1)] + [0] * pad    # 少しでも色のある所
    white = erode(art, Wp, choke)
    edge = dilate(art, Wp, EDGE_PX)
    shadow = [a & ~b for a, b in zip(seen, edge)]                 # 不透明な絵から離れた、うすい影・ぼかし
    base = art if soft == "exclude" else seen
    grown = close(dilate(base, Wp, off), Wp, rc)
    inner = holes(grown, Wp)
    filled = [a | b for a, b in zip(grown, inner)]
    n = pieces(filled)
    if n > 1:
        raise AcrylicError(f"カットした形が {n} つに分かれます。離れた絵を、ほかの絵に近づけるか、つないでください")
    cut, where = filled, None
    if hole == "top":
        x0, _y0, bw, _bh = bbox(filled)
        cx = x0 + bw // 2
        tops = [y for y, q in enumerate(filled) if q >> cx & 1]
        if not tops:
            raise AcrylicError("上のまんなかに、穴をつける所がありません。「穴なし」にしてください")
        near = dilate(base, Wp, ring)
        for up in range(ring):                    # 絵から 2mm 離れるまで、穴を上へずらす（出っぱりがつながる範囲で）
            cy = tops[0] - hr - 1 - up
            hole_rows = disc(cx, cy, hr, Wp, Hp)
            if not any(a & b for a, b in zip(hole_rows, near)):
                break
        else:
            raise AcrylicError(f"金具の穴が、絵に近すぎます（{RING_MM:g}mm より近い）。「穴なし」にしてください")
        tab = disc(cx, cy, hr + ring, Wp, Hp)
        joined = close([a | b for a, b in zip(filled, tab)], Wp, rc)      # 出っぱりのつなぎ目の角を丸める
        joined = [a | b for a, b in zip(joined, holes(joined, Wp))]
        cut = [a & ~c for a, c in zip(joined, hole_rows)]
        where = (cx, cy)
    line = [a & ~b for a, b in zip(cut, erode(cut, Wp, lw))]
    bx, by, bw, bh = bbox(cut)
    cx0, cy0 = max(0, bx - margin), max(0, by - margin)
    W, H = min(Wp, bx + bw + margin) - cx0, min(Hp, by + bh + margin) - cy0
    check_image_size(W, H)
    stats = {"art": count(art), "soft": soft_count(px), "white": count(white), "holes": count(inner),
             "hole_parts": pieces(inner), "off": off, "choke": choke, "line": lw, "round": rc,
             "shadow": count(shadow), "cut_off": count([a & ~b for a, b in zip(seen, cut)])}
    return Result(dpi, W, H, pad - cx0, pad - cy0, crop(white, cx0, cy0, W, H), crop(cut, cx0, cy0, W, H),
                  crop(line, cx0, cy0, W, H),
                  (where[0] - cx0, where[1] - cy0, hr) if where else None, stats, soft)


def soft_edges(px: bytes, w: int, h: int) -> int:
    """うすい影・ぼかし（不透明な絵から EDGE_PX より外の、半分より透明な画素）の数。設定の画面の前に数える。"""
    art = mask(px, w, h)
    edge = dilate(art, w, EDGE_PX)
    return count([a & ~b for a, b in zip(mask(px, w, h, alpha_min=1), edge)])


def soft_note(n: int) -> Optional[str]:
    if n == 0:
        return None
    return (f"注意：この絵には、うすい影やぼかしが {n}px あります。デザインのふちに影やぼかしを使わないように"
            "書く印刷所があります。最初は、カットの形に入れません（不透明な絵に合わせます）")


def naive_white(px: bytes, w: int, h: int) -> List[int]:
    """失敗の見本：少しでも色のある所（アルファが 0 より大きい所）を、縮めずに白版にする。"""
    return mask(px, w, h, alpha_min=1)


def naive_cut(px: bytes, w: int, h: int, off: int) -> List[int]:
    """失敗の見本：絵を広げただけ（穴をふさがない・分かれても気づかない）。"""
    return dilate(mask(px, w, h), w, off)


def describe(r: Result, hole: str) -> List[str]:
    s = r.stats
    out = []
    if s["shadow"]:
        out.append(f"注意：絵のふちに、うすい影やぼかし（不透明な絵から {EDGE_PX}px より外の、半分より透明な画素）が "
                   f"{s['shadow']}px あります。デザインのふちに影やぼかしを使わないように書く印刷所があります")
        if r.soft == "exclude":
            out.append(f"うすい影・ぼかしはカットの形に入れず、不透明な絵に合わせました。カットラインの外の {s['cut_off']}px は切り落とされます")
        else:
            out.append("うすい影・ぼかしもカットの形に入れました（白の下地なしで透けます）")
    out += [f"できあがり {r.W}×{r.H}px（{px_mm(r.W, r.dpi):.1f}×{px_mm(r.H, r.dpi):.1f}mm・{r.dpi}dpi）",
           f"白版：不透明な所を {s['choke']}px（{px_mm(s['choke'], r.dpi):.2f}mm）内側に縮めた・{s['white']}px",
           f"カットライン：絵から {s['off']}px（{px_mm(s['off'], r.dpi):.2f}mm）外・線 {s['line']}px"]
    if s["soft"]:
        out.append(f"半分より透明な画素 {s['soft']}px は、白版に入れません（白の下地なしで透けます）")
    out.append(f"くぼみの角は半径 {ROUND_MM:g}mm で丸めました（あいだが {2 * ROUND_MM:g}mm より細いすき間は、つなぎました）")
    if s["hole_parts"]:
        out.append(f"カットの形の中の穴 {s['hole_parts']} つ（{s['holes']}px）は、ふさぎました（中抜きはしません）")
    if r.hole:
        out.append(f"金具の穴：直径 {HOLE_MM:g}mm・まわり {RING_MM:g}mm（外径 {HOLE_MM + 2 * RING_MM:g}mm）を上のまんなかに")
    else:
        out.append("金具の穴はつけていません")
    return out


def to_alpha(rows: List[int], w: int) -> bytes:
    """形を、1 画素 1 バイトのアルファ（0 か 255）にする。"""
    t = bytes.maketrans(b"01", b"\x00\xff")
    return b"".join(format(q, f"0{w}b")[::-1].encode().translate(t) for q in rows)
