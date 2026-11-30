# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ピントの合ったところを見つける（core.focus）。ステップ3-5 焦点領域を選択。

AI ではない手元の計算です（ラプラシアン：となりの画素との明るさの差の差）。GIMP なしで動き、ネットにはつながりません。

流れ
1. 明るさだけにする（gray）
2. 3×3 で軽くならす（smooth）。ノイズ（ざらつき）をピントと取りちがえないため
3. ラプラシアンの大きさ（laplacian）
4. まわりの四角の平均（box_mean）。点ではなく「面」で見るため
5. しきい値は写真ごとに決める（otsu）。決まった数で切ると、暗い写真で何も選ばれなかった
6. 小さすぎるかたまりは捨てる（drop_small）
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

MAX_SIDE = 640                  # 調べる大きさ（長い辺）。結果のマスクは、もとの大きさに戻す
MIN_ENERGY = 0.5                # これより小さい差は、模様ではなく計算の誤差とみなす（1 色の写真で 9% を選んだ）


class FocusError(ValueError):
    pass


def analysis_size(w: int, h: int, max_side: int = MAX_SIDE) -> Tuple[int, int]:
    r = min(1.0, max_side / max(w, h))
    return max(1, round(w * r)), max(1, round(h * r))


def gray(data: bytes, w: int, h: int, ch: int = 4) -> Tuple[List[float], List[int]]:
    """明るさ（0〜255）と、α（透明なところは調べない）。"""
    if len(data) != w * h * ch:
        raise FocusError("画素の数が大きさと合いません")
    lum, alpha = [0.0] * (w * h), [255] * (w * h)
    for i in range(w * h):
        p = i * ch
        lum[i] = 0.299 * data[p] + 0.587 * data[p + 1] + 0.114 * data[p + 2]
        if ch == 4:
            alpha[i] = data[p + 3]
    return lum, alpha


def smooth(v: Sequence[float], w: int, h: int) -> List[float]:
    """3×3 の平均（端はある画素だけで）。"""
    return box_mean(v, w, h, 1)


def laplacian(v: Sequence[float], w: int, h: int) -> List[float]:
    """上下左右との差の合計の大きさ。端は、となりの代わりに自分を使う。"""
    out = [0.0] * (w * h)
    for y in range(h):
        row = y * w
        up = (y - 1 if y else y) * w
        dn = (y + 1 if y < h - 1 else y) * w
        for x in range(w):
            l = x - 1 if x else x
            r = x + 1 if x < w - 1 else x
            out[row + x] = abs(v[up + x] + v[dn + x] + v[row + l] + v[row + r] - 4 * v[row + x])
    return out


def box_mean(v: Sequence[float], w: int, h: int, r: int) -> List[float]:
    """まわり (2r+1)×(2r+1) の平均。積分画像で、r が大きくても速さは同じ。"""
    s = [0.0] * ((w + 1) * (h + 1))
    for y in range(h):
        acc = 0.0
        base, prev = (y + 1) * (w + 1), y * (w + 1)
        for x in range(w):
            acc += v[y * w + x]
            s[base + x + 1] = s[prev + x + 1] + acc
    out = [0.0] * (w * h)
    for y in range(h):
        y0, y1 = max(0, y - r), min(h, y + r + 1)
        for x in range(w):
            x0, x1 = max(0, x - r), min(w, x + r + 1)
            tot = s[y1 * (w + 1) + x1] - s[y0 * (w + 1) + x1] - s[y1 * (w + 1) + x0] + s[y0 * (w + 1) + x0]
            out[y * w + x] = tot / ((y1 - y0) * (x1 - x0))
    return out


def otsu(v: Sequence[float], bins: int = 256) -> float:
    """大津の方法：2 つの組に分けたとき、組の間のちらばりがいちばん大きくなるしきい値。"""
    top = sorted(v)[min(len(v) - 1, int(len(v) * 0.995))] or 1.0   # とびぬけた値に引っぱられないよう
    hist = [0] * bins
    for x in v:
        hist[min(bins - 1, int(x / top * (bins - 1)))] += 1
    total, sum_all = len(v), sum(i * c for i, c in enumerate(hist))
    best, best_t, w0, sum0 = -1.0, 0, 0, 0.0
    for t in range(bins):
        w0 += hist[t]
        if w0 == 0 or w0 == total:
            continue
        sum0 += t * hist[t]
        m0, m1 = sum0 / w0, (sum_all - sum0) / (total - w0)
        between = w0 * (total - w0) * (m0 - m1) ** 2
        if between > best:
            best, best_t = between, t
    return (best_t + 0.5) / (bins - 1) * top


def drop_small(mask: bytearray, w: int, h: int, min_area: int) -> bytearray:
    """つながった選択（上下左右）のうち、min_area より小さいかたまりを捨てる。"""
    seen = bytearray(w * h)
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        stack, comp = [start], []
        seen[start] = 1
        while stack:
            i = stack.pop()
            comp.append(i)
            x, y = i % w, i // w
            for j in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, (i - w) if y else -1,
                      (i + w) if y < h - 1 else -1):
                if j >= 0 and mask[j] and not seen[j]:
                    seen[j] = 1
                    stack.append(j)
        if len(comp) < min_area:
            for i in comp:
                mask[i] = 0
    return mask


def window(w: int, h: int) -> int:
    """面で見るときの四角の半分の幅。画像の長い辺の 1/40（最低 3）。"""
    return max(3, max(w, h) // 40)


def focus_mask(data: bytes, w: int, h: int, shift: int = 0, ch: int = 4) -> Tuple[bytearray, dict]:
    """ピントの合ったところを 255、それ以外を 0 にしたマスクと、途中の数。"""
    if isinstance(shift, bool) or not isinstance(shift, int) or not -50 <= shift <= 50:
        raise FocusError("しきい値の調整は -50〜50 の整数にしてください")
    lum, alpha = gray(data, w, h, ch)
    energy = box_mean(laplacian(smooth(lum, w, h), w, h), w, h, window(w, h))
    t = max(MIN_ENERGY, otsu(energy) * (1 + shift / 100))
    mask = bytearray(255 if e > t and a >= 128 else 0 for e, a in zip(energy, alpha))
    drop_small(mask, w, h, max(16, w * h // 100))
    return mask, {"threshold": t, "selected": sum(1 for m in mask if m) / (w * h)}


# ---- 失敗の見本（ツールからは呼ばない） ------------------------------------------------

def focus_mask_naive(data: bytes, w: int, h: int, fixed: float = 20.0, ch: int = 4) -> bytearray:
    """失敗の見本：ならさず、点ごとのラプラシアンを、決まった数で切る。"""
    lum, _ = gray(data, w, h, ch)
    return bytearray(255 if e > fixed else 0 for e in laplacian(lum, w, h))


def focus_mask_fixed(data: bytes, w: int, h: int, fixed: float = 20.0, ch: int = 4) -> bytearray:
    """失敗の見本：面で見るが、しきい値は決まった数。"""
    lum, _ = gray(data, w, h, ch)
    energy = box_mean(laplacian(smooth(lum, w, h), w, h), w, h, window(w, h))
    return bytearray(255 if e > fixed else 0 for e in energy)


def focus_mask_rough(data: bytes, w: int, h: int, ch: int = 4) -> bytearray:
    """失敗の見本：面で見て、しきい値も写真ごとに決めるが、先にならさない。"""
    lum, _ = gray(data, w, h, ch)
    energy = box_mean(laplacian(lum, w, h), w, h, window(w, h))
    t = otsu(energy)
    return bytearray(255 if e > t else 0 for e in energy)


def coverage(mask: Sequence[int], w: int, box: Tuple[int, int, int, int]) -> Tuple[float, float]:
    """box（x, y, 幅, 高さ）の中で選んだ割合と、外で選んだ割合。"""
    bx, by, bw, bh = box
    inside = outside = n_in = n_out = 0
    for i, m in enumerate(mask):
        x, y = i % w, i // w
        if bx <= x < bx + bw and by <= y < by + bh:
            n_in += 1
            inside += m > 0
        else:
            n_out += 1
            outside += m > 0
    return inside / max(1, n_in), outside / max(1, n_out)


def pieces(mask: Sequence[int], w: int, h: int) -> int:
    """つながった選択のかたまりの数。"""
    m = bytearray(1 if v else 0 for v in mask)
    n = 0
    for s in range(w * h):
        if m[s] != 1:
            continue
        n += 1
        stack = [s]
        m[s] = 2
        while stack:
            i = stack.pop()
            x, y = i % w, i // w
            for j in ((i - 1) if x else -1, (i + 1) if x < w - 1 else -1, (i - w) if y else -1,
                      (i + w) if y < h - 1 else -1):
                if j >= 0 and m[j] == 1:
                    m[j] = 2
                    stack.append(j)
    return n
