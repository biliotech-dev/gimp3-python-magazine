# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""カラーの適用（core.colormatch）。ステップ3-10 Match Color。

- 参照のレイヤーの色の「平均」と「ばらつき（標準偏差）」に、もう 1 枚の色を合わせる（Reinhard ほか 2001 の色の移し替え）
- 合わせるのは L*a*b*（明るさ L* と、2 つの色の向き a*・b*）。RGB で合わせると、白や灰色に色がつきやすい
- ばらつきの比は 0.25〜4 倍に抑える（のっぺりした絵の小さなノイズを、何十倍にもしないため）
- 参照は、選択範囲の中だけで数えられる（空や壁の色に引っぱられないため）
- AI ではない手元の計算。ネットにつながない。外部ライブラリも使わない
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

MAX_PIXELS = 4_000_000          # 合わせるレイヤーの上限（色ごとに 1 回だけ計算するので、写真でも数秒）
SAMPLE = 200_000                # 平均とばらつきを数えるときの画素の数（多ければ間引く）
RATIO = (0.25, 4.0)             # ばらつきの比の範囲
MIN_STD = 1.0                   # これより小さいばらつきは 1 とみなす
WHITE = (0.95047, 1.0, 1.08883)  # D65


class ColorMatchError(ValueError):
    pass


def _lin(c: int) -> float:
    v = c / 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gam(v: float) -> int:
    v = 12.92 * v if v <= 0.0031308 else 1.055 * max(v, 0.0) ** (1 / 2.4) - 0.055
    return 0 if v <= 0 else 255 if v >= 1 else int(v * 255 + 0.5)


LIN = [_lin(i) for i in range(256)]


def _f(t: float) -> float:
    return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116


def _finv(t: float) -> float:
    return t ** 3 if t ** 3 > 216 / 24389 else (116 * t - 16) / (24389 / 27)


def to_lab(r: int, g: int, b: int) -> Tuple[float, float, float]:
    """sRGB（0〜255）→ L*a*b*（D65）。"""
    lr, lg, lb = LIN[r], LIN[g], LIN[b]
    x = (0.4124564 * lr + 0.3575761 * lg + 0.1804375 * lb) / WHITE[0]
    y = (0.2126729 * lr + 0.7151522 * lg + 0.0721750 * lb) / WHITE[1]
    z = (0.0193339 * lr + 0.1191920 * lg + 0.9503041 * lb) / WHITE[2]
    fx, fy, fz = _f(x), _f(y), _f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def to_rgb(l: float, a: float, b: float) -> Tuple[int, int, int]:
    fy = (l + 16) / 116
    x, y, z = _finv(fy + a / 500) * WHITE[0], _finv(fy) * WHITE[1], _finv(fy - b / 200) * WHITE[2]
    lr = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    lg = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    lb = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return _gam(lr), _gam(lg), _gam(lb)


def check_size(w: int, h: int) -> None:
    if w * h > MAX_PIXELS:
        raise ColorMatchError(f"レイヤーが大きすぎます（{w}×{h}＝{w * h:,} 画素、上限 {MAX_PIXELS:,}）。先に縮めるか、切り抜いてください")


def check_strength(s: float) -> float:
    if isinstance(s, bool) or not isinstance(s, (int, float)) or not 0 <= s <= 1:
        raise ColorMatchError("強さは 0〜1 にしてください")
    return float(s)


def mask_alpha(px: bytes, mask: Optional[bytes]) -> bytes:
    """レイヤーマスク（0〜255、1 画素 1 バイト）を、不透明さ（α）に掛け合わせる。マスクがなければそのまま。

    GIMP のレイヤーの画素は、レイヤーマスクで隠しても不透明のまま残る（ステップ3-4 のツールの結果もそう）。
    掛け合わせておけば、stats() の「α が 128 より小さい画素は数えない」が、マスクで隠したところにも効く。
    """
    if mask is None:
        return px
    if len(mask) * 4 != len(px):
        raise ValueError("レイヤーマスクの大きさが、レイヤーと合いません")
    out = bytearray(px)
    for i in range(len(mask)):
        out[i * 4 + 3] = (px[i * 4 + 3] * mask[i] + 127) // 255
    return bytes(out)


def stats(px: bytes, mask: Optional[bytes] = None, space: str = "lab",
          skip_transparent: bool = True) -> Dict[str, List[float]]:
    """RGBA の並びの、色の平均とばらつき（3 つずつ）。mask（0〜255）が 128 以上の画素だけ、透明は数えない。

    skip_transparent=False は失敗の見本（透明な画素の、見えない色まで数える）。"""
    n = len(px) // 4
    step = max(1, n // SAMPLE)
    vals = []
    for i in range(0, n, step):
        if (skip_transparent and px[i * 4 + 3] < 128) or (mask is not None and mask[i] < 128):
            continue
        r, g, b = px[i * 4], px[i * 4 + 1], px[i * 4 + 2]
        vals.append(to_lab(r, g, b) if space == "lab" else (r, g, b))
    if not vals:
        raise ColorMatchError("色を数える画素がありません（選択範囲の中が空か、全部透明です）")
    mean = [sum(v[c] for v in vals) / len(vals) for c in range(3)]
    std = [(sum((v[c] - mean[c]) ** 2 for v in vals) / len(vals)) ** 0.5 for c in range(3)]
    return {"mean": mean, "std": std, "count": [len(vals)] * 3}


def plan(src: Dict, ref: Dict, limit: bool = True) -> List[Tuple[float, float]]:
    """チャンネルごとの (かける数, 足す数)。v' = v × k + d。limit=False は失敗の見本（比を抑えない）。"""
    out = []
    for c in range(3):
        s, r = src["std"][c], ref["std"][c]
        if limit:
            k = max(RATIO[0], min(RATIO[1], max(r, MIN_STD) / max(s, MIN_STD)))
        else:
            k = r / s                       # s が 0 なら ZeroDivisionError
        out.append((k, ref["mean"][c] - src["mean"][c] * k))
    return out


def apply(px: bytes, coef: Sequence[Tuple[float, float]], strength: float = 0.8,
          lightness: bool = True, space: str = "lab") -> bytes:
    """色を移す。同じ色は 1 回だけ計算する（写真でも、ちがう色の数はふつう画素の数よりずっと少ない）。"""
    check_strength(strength)
    cache: Dict[int, bytes] = {}
    out = bytearray(px)
    for i in range(0, len(px), 4):
        key = px[i] << 16 | px[i + 1] << 8 | px[i + 2]
        hit = cache.get(key)
        if hit is None:
            r, g, b = px[i], px[i + 1], px[i + 2]
            if space == "lab":
                v = to_lab(r, g, b)
                nv = [v[c] * coef[c][0] + coef[c][1] for c in range(3)]
                if not lightness:
                    nv[0] = v[0]
                mix = [v[c] + (nv[c] - v[c]) * strength for c in range(3)]
                hit = bytes(to_rgb(*mix))
            else:
                v = (r, g, b)
                hit = bytes(max(0, min(255, int(v[c] + (v[c] * coef[c][0] + coef[c][1] - v[c]) * strength + 0.5)))
                            for c in range(3))
            cache[key] = hit
        out[i:i + 3] = hit
    return bytes(out)


def clipped(px: bytes, coef: Sequence[Tuple[float, float]], space: str = "rgb") -> int:
    """失敗の見本の数え方：RGB で移したとき、0〜255 の外に出て切り捨てられる値の数。"""
    n = 0
    for i in range(0, len(px), 4):
        for c in range(3):
            v = px[i + c] * coef[c][0] + coef[c][1]
            if v < 0 or v > 255:
                n += 1
    return n


def chroma(px: bytes, region: Sequence[bool]) -> Tuple[float, float, float]:
    """region の平均の (L*, a*, b*)。"""
    vals = [to_lab(px[i * 4], px[i * 4 + 1], px[i * 4 + 2]) for i in range(len(px) // 4) if region[i]]
    return tuple(round(sum(v[c] for v in vals) / len(vals), 1) for c in range(3))
