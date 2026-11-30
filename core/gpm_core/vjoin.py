# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-33：上下の画面を重なりでつなぐ（つなぎ合わせのモデルは使わない。GIMP なしで動く）。

- 幅が同じ 2〜6 枚を、上下の重なり（行の差がいちばん小さいところ）でつなぐ
- OpenCV の Stitcher も、特徴点のモデルも使わない。左右のずれは扱わない
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from . import selectai as S

MAX_PIXELS = 1_000_000
MAX_LAYERS = 6
MIN_OVERLAP = 4
MAX_DIFF = 20
NOTE = ("結果は目安です。このツールはつなぎ合わせのモデルを動かしていません。"
        "幅が同じ絵の、上下の重なりを行の差で探してつないだだけです。"
        "左右のずれは扱いません。最後は、自分の目で確かめてください")

Layer = Tuple[bytes, int, int]


class VJoinError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise VJoinError("幅と高さは 1 画素以上にしてください")
    if w * h > MAX_PIXELS:
        raise VJoinError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_lib() -> None:
    raise VJoinError("このツールは、OpenCV の Stitcher などのつなぎ合わせのツールを使いません。上下の重なりを手元で探します")


def naive_stack(layers: Sequence[Layer]) -> Tuple[bytes, int, int]:
    """失敗の見本：重なりを見ず、そのまま縦に並べる。"""
    if not layers:
        raise VJoinError("つなぐ絵がありません")
    w = layers[0][1]
    h = sum(h for _d, _w, h in layers)
    out = bytearray(w * h * 4)
    y0 = 0
    for data, lw, lh in layers:
        if lw != w:
            raise VJoinError("幅が違う絵は、そのまま並べられません")
        out[y0 * w * 4:(y0 + lh) * w * 4] = data
        y0 += lh
    return bytes(out), w, h


def check_layers(layers: Sequence[Layer]) -> List[Layer]:
    if not (2 <= len(layers) <= MAX_LAYERS):
        raise VJoinError(f"つなぐ絵は 2〜{MAX_LAYERS} 枚にしてください")
    w0 = None
    out: List[Layer] = []
    for data, w, h in layers:
        check_size(w, h)
        if len(data) != w * h * 4:
            raise VJoinError("画素の数が合いません")
        if w0 is None:
            w0 = w
        elif w != w0:
            raise VJoinError("幅が同じ絵を選んでください。左右のずれは扱いません")
        out.append((data, w, h))
    return out


def _row_diff(a: bytes, b: bytes, w: int, ya: int, yb: int) -> float:
    ia = ya * w * 4
    ib = yb * w * 4
    s = 0
    n = 0
    for x in range(w):
        aa = a[ia + x * 4 + 3]
        ba = b[ib + x * 4 + 3]
        if aa < 8 and ba < 8:
            continue
        s += max(abs(a[ia + x * 4] - b[ib + x * 4]),
                 abs(a[ia + x * 4 + 1] - b[ib + x * 4 + 1]),
                 abs(a[ia + x * 4 + 2] - b[ib + x * 4 + 2]))
        n += 1
    return s / n if n else 255.0


def find_overlap(upper: bytes, uw: int, uh: int, lower: bytes, lw: int, lh: int) -> int:
    if uw != lw:
        raise VJoinError("幅が同じ絵を選んでください。左右のずれは扱いません")
    lo = MIN_OVERLAP
    hi = max(lo, min(uh, lh) * 2 // 3)
    best_k, best_s = lo, 1e9
    for k in range(lo, hi + 1):
        s = 0.0
        for i in range(k):
            s += _row_diff(upper, lower, uw, uh - k + i, i)
        s /= k
        # 差が同じなら、より長い重なりを採る（同じ色の帯で短い重なりに流れないように）
        if s + 0.5 < best_s or (s <= best_s + 0.5 and k > best_k and s <= MAX_DIFF):
            best_s, best_k = s, k
    if best_s > MAX_DIFF:
        raise VJoinError("上下の重なりが見つかりませんでした。しきい値を見直すか、幅が同じ絵かを確かめてください")
    if best_k == hi:
        raise VJoinError("重なりの位置が探す範囲の端です。範囲を広げるか、絵を確かめてください")
    return best_k


def join(layers: Sequence[Layer]) -> Tuple[bytes, int, int, List[int]]:
    items = check_layers(layers)
    overlaps: List[int] = []
    w = items[0][1]
    total = items[0][2]
    for i in range(len(items) - 1):
        a, aw, ah = items[i]
        b, bw, bh = items[i + 1]
        k = find_overlap(a, aw, ah, b, bw, bh)
        overlaps.append(k)
        total += bh - k
    check_size(w, total)
    out = bytearray(w * total * 4)
    out[0:items[0][1] * items[0][2] * 4] = items[0][0]
    y0 = items[0][2]
    for i, (data, lw, lh) in enumerate(items[1:], start=0):
        k = overlaps[i]
        start = k
        out[y0 * w * 4:(y0 + lh - start) * w * 4] = data[start * w * 4:]
        y0 += lh - start
    return bytes(out), w, total, overlaps


def describe(n: int, w: int, h: int, overlaps: Sequence[int]) -> str:
    ov = "、".join(str(k) for k in overlaps)
    return f"{n} 枚をつなぎ {w}×{h} にしました（重なり {ov} 行。つなぎ合わせのモデルは使わない）"
