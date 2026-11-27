# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""HDR に統合（core.hdrmerge）。ステップ3-12 HDR に統合（露出合成）。

- 明るさを変えて撮った 2〜5 枚を、1 枚にまとめる（Mertens・Kautz・Van Reeth 2007 の露出合成）
- 画素ごとに「くっきり（コントラスト）・色の濃さ（彩度）・ほどよい明るさ」で重みを決め、
  ラプラシアンピラミッド（細かさごとに分けた絵）の段ごとにまぜる。重みをそのまま画素でまぜると、境目にむらが出る
- 重ねる前に、ずれを確かめる（Ward 2003 の、真ん中の明るさで白黒に分けた絵「MTB」をずらして比べる）
- AI ではない手元の計算。ネットにつながない。外部ライブラリも使わない
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

MAX_PIXELS = 1_000_000          # 1 枚の上限（Python で計算するので、写真は先に縮める）
MIN_LAYERS, MAX_LAYERS = 2, 5
SIGMA = 0.2                     # ほどよい明るさの幅（0.5 から離れるほど重みが下がる）
EPS = 1e-12
SHIFT_SIDE = 256                # ずれを探すピラミッドの、いちばん粗い段の長い辺（これ以下）
MAX_SHIFT = 6                   # いちばん粗い段で、上下左右に何画素までずらして比べるか

Channels = List[List[float]]    # [R, G, B]、それぞれ w*h の 0〜1


class HDRError(ValueError):
    pass


def check_layers(sizes: Sequence[Tuple[int, int]]) -> Tuple[int, int]:
    if not MIN_LAYERS <= len(sizes) <= MAX_LAYERS:
        raise HDRError(f"明るさのちがう写真のレイヤーを {MIN_LAYERS}〜{MAX_LAYERS} 枚選んでください（いまは {len(sizes)} 枚）")
    w, h = sizes[0]
    if any(s != (w, h) for s in sizes):
        raise HDRError("レイヤーの大きさがそろっていません。同じ大きさの写真を選んでください")
    if w * h > MAX_PIXELS:
        raise HDRError(f"レイヤーが大きすぎます（{w}×{h}＝{w * h:,} 画素、上限 {MAX_PIXELS:,}）。先に縮めてください")
    return w, h


def to_channels(px: bytes, n: int) -> Channels:
    return [[px[i * 4 + c] / 255.0 for i in range(n)] for c in range(3)]


def to_bytes(ch: Channels, n: int) -> bytes:
    out = bytearray(n * 4)
    for c in range(3):
        src = ch[c]
        for i in range(n):
            v = src[i]
            out[i * 4 + c] = 0 if v <= 0 else 255 if v >= 1 else int(v * 255 + 0.5)
    for i in range(n):
        out[i * 4 + 3] = 255
    return bytes(out)


def gray(ch: Channels) -> List[float]:
    r, g, b = ch
    return [(r[i] + g[i] + b[i]) / 3 for i in range(len(r))]


def weight(ch: Channels, w: int, h: int) -> List[float]:
    """コントラスト（明るさのラプラシアンの大きさ）×彩度（RGB のばらつき）×ほどよい明るさ。"""
    gy = gray(ch)
    r, g, b = ch
    k = 2 * SIGMA * SIGMA
    out = [0.0] * (w * h)
    for y in range(h):
        up, dn = max(y - 1, 0) * w, min(y + 1, h - 1) * w
        row = y * w
        for x in range(w):
            i = row + x
            lap = abs(gy[up + x] + gy[dn + x] + gy[row + max(x - 1, 0)] + gy[row + min(x + 1, w - 1)] - 4 * gy[i])
            m = (r[i] + g[i] + b[i]) / 3
            sat = math.sqrt(((r[i] - m) ** 2 + (g[i] - m) ** 2 + (b[i] - m) ** 2) / 3)
            well = math.exp(-((r[i] - 0.5) ** 2 + (g[i] - 0.5) ** 2 + (b[i] - 0.5) ** 2) / k)
            out[i] = lap * sat * well + EPS
    return out


def normalize(ws: List[List[float]]) -> List[List[float]]:
    n = len(ws[0])
    out = [[0.0] * n for _ in ws]
    for i in range(n):
        s = sum(wk[i] for wk in ws)
        for k, wk in enumerate(ws):
            out[k][i] = wk[i] / s
    return out


def _blur(a: List[float], w: int, h: int) -> List[float]:
    k = (1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16)
    t = [0.0] * (w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            t[row + x] = sum(k[j] * a[row + min(max(x + j - 2, 0), w - 1)] for j in range(5))
    o = [0.0] * (w * h)
    for y in range(h):
        rows = [min(max(y + j - 2, 0), h - 1) * w for j in range(5)]
        row = y * w
        for x in range(w):
            o[row + x] = sum(k[j] * t[rows[j] + x] for j in range(5))
    return o


def reduce(a: List[float], w: int, h: int) -> Tuple[List[float], int, int]:
    b = _blur(a, w, h)
    nw, nh = (w + 1) // 2, (h + 1) // 2
    return [b[(2 * y) * w + 2 * x] for y in range(nh) for x in range(nw)], nw, nh


def expand(a: List[float], w: int, h: int, tw: int, th: int) -> List[float]:
    """小さい段を、となりの大きい段の大きさに、線形にひきのばす。"""
    out = [0.0] * (tw * th)
    for y in range(th):
        fy = min(y / 2, h - 1)
        y0 = int(fy)
        y1 = min(y0 + 1, h - 1)
        ty = fy - y0
        for x in range(tw):
            fx = min(x / 2, w - 1)
            x0 = int(fx)
            x1 = min(x0 + 1, w - 1)
            tx = fx - x0
            top = a[y0 * w + x0] * (1 - tx) + a[y0 * w + x1] * tx
            bot = a[y1 * w + x0] * (1 - tx) + a[y1 * w + x1] * tx
            out[y * tw + x] = top * (1 - ty) + bot * ty
    return out


def levels_for(w: int, h: int) -> int:
    n, s = 1, min(w, h)
    while s >= 16 and n < 8:
        s = (s + 1) // 2
        n += 1
    return n


def fuse(images: Sequence[Channels], w: int, h: int, pyramid: bool = True,
         weights: Optional[List[List[float]]] = None) -> Channels:
    """重みでまぜる。pyramid=False なら、画素ごとにそのまま重みでまぜる（失敗の見本）。"""
    ws = normalize(weights or [weight(im, w, h) for im in images])
    n = w * h
    if not pyramid:
        return [[sum(ws[k][i] * images[k][c][i] for k in range(len(images))) for i in range(n)] for c in range(3)]
    nl = levels_for(w, h)
    out: Channels = []
    for c in range(3):
        acc = None
        for k, im in enumerate(images):
            g, gw, sizes = ws[k], [], []
            a, cw, chh = im[c], w, h
            wt = g
            lap = []
            for lv in range(nl):
                sizes.append((cw, chh))
                gw.append(wt)
                if lv == nl - 1:
                    lap.append(a)
                    break
                sa, nw, nh = reduce(a, cw, chh)
                up = expand(sa, nw, nh, cw, chh)
                lap.append([a[i] - up[i] for i in range(cw * chh)])
                wt, _, _ = reduce(wt, cw, chh)
                a, cw, chh = sa, nw, nh
            part = [[gw[lv][i] * lap[lv][i] for i in range(len(lap[lv]))] for lv in range(nl)]
            acc = part if acc is None else [[acc[lv][i] + part[lv][i] for i in range(len(part[lv]))] for lv in range(nl)]
        res = acc[-1]
        for lv in range(nl - 2, -1, -1):
            cw, chh = sizes[lv]
            pw, ph = sizes[lv + 1]
            up = expand(res, pw, ph, cw, chh)
            res = [acc[lv][i] + up[i] for i in range(cw * chh)]
        out.append(res)
    return out


def _gray_full(px: bytes, w: int, h: int) -> List[float]:
    return [(px[i * 4] + px[i * 4 + 1] + px[i * 4 + 2]) / 3 for i in range(w * h)]


def _half(g: List[float], w: int, h: int) -> Tuple[List[float], int, int]:
    """2×2 の平均で、半分の大きさにする。"""
    nw, nh = max(1, w // 2), max(1, h // 2)
    out = []
    for y in range(nh):
        r0, r1 = (2 * y) * w, min(2 * y + 1, h - 1) * w
        for x in range(nw):
            x0, x1 = 2 * x, min(2 * x + 1, w - 1)
            out.append((g[r0 + x0] + g[r0 + x1] + g[r1 + x0] + g[r1 + x1]) / 4)
    return out, nw, nh


def mtb(g: List[float]) -> Tuple[List[bool], List[bool]]:
    """真ん中の明るさで白黒に分けた絵と、真ん中に近すぎて数えない画素の印（Ward 2003）。"""
    med = sorted(g)[len(g) // 2]
    return [v > med for v in g], [abs(v - med) > 4 for v in g]


def _rows(bits: List[bool], w: int, h: int) -> List[int]:
    """1 行を 1 つの整数のビットにする（x 番目の画素が x ビット目）。"""
    out = []
    for y in range(h):
        v = 0
        for x in range(w - 1, -1, -1):
            v = (v << 1) | bits[y * w + x]
        out.append(v)
    return out


def _err(a, ea, b, eb, w: int, h: int, dx: int, dy: int) -> float:
    """b を (dx, dy) だけずらして a と比べたときの、食いちがいの割合（数えない画素を除く）。"""
    full = (1 << w) - 1
    bad = tot = 0
    for y in range(max(0, dy), min(h, h + dy)):
        j = y - dy
        if dx >= 0:
            bs, es = (b[j] << dx) & full, (eb[j] << dx) & full
        else:
            bs, es = b[j] >> -dx, eb[j] >> -dx
        m = ea[y] & es
        tot += m.bit_count()
        bad += ((a[y] ^ bs) & m).bit_count()
    return bad / tot if tot else 1.0


def shift_floor(dx: int, dy: int) -> int:
    """範囲の端に当たったときの「少なくとも何画素ずれているか」（見つけたずれの大きいほう）。

    端に当たると、本当のずれはそれ以上かもしれず、向きも折り返して逆に出ることがある
    （240×160 で 12 画素ずらすと -6 と出た）。大きさの下限としてだけ使う。
    """
    return max(abs(dx), abs(dy))


def shift_limit(w: int, h: int) -> int:
    """find_shift が探せるずれの大きさ（元の画素）。いちばん粗い段の ±MAX_SHIFT を、元の大きさに直したもの。"""
    k = 1
    while max(w, h) > SHIFT_SIDE:
        w, h, k = max(1, w // 2), max(1, h // 2), k * 2
    return MAX_SHIFT * k


def find_shift(a: bytes, b: bytes, w: int, h: int) -> Tuple[int, int, float, float, bool]:
    """b を何画素ずらすと a に重なるか（Ward 2003 のピラミッド）。

    いちばん粗い段（長い辺が SHIFT_SIDE 以下）で ±MAX_SHIFT を総当たりし、
    そこから 1 段ずつ元の大きさまで、2 倍にしたずれのまわり ±1 を探し直す。元の大きさで 1 画素単位。
    返すもの：ずれ（横・縦、元の画素）、ずらしたときの食いちがい、ずらさないときの食いちがい、
    いちばん粗い段で探す範囲の端に当たったか（当たったら、本当のずれはもっと大きいかもしれない）。
    """
    ga, gb = _gray_full(a, w, h), _gray_full(b, w, h)
    pyr = [(ga, gb, w, h)]
    while max(pyr[-1][2], pyr[-1][3]) > SHIFT_SIDE:
        pa, pb, cw, ch = pyr[-1]
        na, nw, nh = _half(pa, cw, ch)
        nb, _, _ = _half(pb, cw, ch)
        pyr.append((na, nb, nw, nh))
    dx = dy = 0
    edge = False
    for lv in range(len(pyr) - 1, -1, -1):
        pa, pb, cw, ch = pyr[lv]
        ba, ea = mtb(pa)
        bb, eb = mtb(pb)
        A, EA, B, EB = _rows(ba, cw, ch), _rows(ea, cw, ch), _rows(bb, cw, ch), _rows(eb, cw, ch)
        if lv == len(pyr) - 1:
            cands = [(x, y) for y in range(-MAX_SHIFT, MAX_SHIFT + 1) for x in range(-MAX_SHIFT, MAX_SHIFT + 1)]
        else:
            dx, dy = dx * 2, dy * 2
            cands = [(dx + x, dy + y) for y in (-1, 0, 1) for x in (-1, 0, 1)]
        best = min(((_err(A, EA, B, EB, cw, ch, x, y), x, y) for x, y in cands),
                   key=lambda t: (round(t[0], 9), abs(t[1]) + abs(t[2])))
        _e, dx, dy = best
        if lv == len(pyr) - 1:
            edge = max(abs(dx), abs(dy)) == MAX_SHIFT
        if lv == 0:
            return dx, dy, best[0], _err(A, EA, B, EB, cw, ch, 0, 0), edge
    raise AssertionError("ここには来ない")


def shares(ws: List[List[float]]) -> List[float]:
    """それぞれの写真が、合成にどれだけ使われたか（重みの平均、合計 1）。"""
    nw = normalize(ws)
    return [sum(w) / len(w) for w in nw]


def reference_index(grays: Sequence[float]) -> int:
    """ずれを比べる基準：明るさの平均が、真ん中の写真。"""
    order = sorted(range(len(grays)), key=lambda k: grays[k])
    return order[len(order) // 2]


def std(vals: Sequence[float]) -> float:
    m = sum(vals) / len(vals)
    return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))
