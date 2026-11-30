# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-21：小さすぎる文字・細すぎる線の警告（GIMP なしで動く部分）。

- 大きさは、画面に表示したときの CSS px で見る（画像の px × 表示する幅 ÷ 画像の幅）
- 文字の下限は 11px。Apple のヒューマンインターフェイスガイドラインの、iOS の文字の最小 11pt を、
  CSS の 1px ≒ iOS の 1pt とみなして借りたもの（このツールの目安）
- 線の太さは、色のついた画素ごとに、横・縦・斜め 2 方向の「つながりの長さ」の、いちばん短いものとする
  （斜めの 1 歩は √2 として数える）。その真ん中の値（ふつうの太さ）が、表示で 1px 未満なら「細い」
  （このツールの目安。1px 未満になる画素の割合も、参考に出す）
- 結果は目安。読めるかどうかの保証ではない（T17）。結果の文に毎回書く
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

MIN_TEXT_PX = 11.0          # 文字（Apple の iOS の最小 11pt から借りた目安）
MIN_LINE_PX = 1.0           # 線（このツールの目安）
ALPHA_MIN = 128             # これより透明な画素は、色がついていないとみなす
MAX_LAYERS = 50
MAX_PIXELS = 4_000_000      # 1 枚のレイヤーで調べる画素（中身の四角）の上限
MIN_SHOW, MAX_SHOW = 0, 20000
DISCLAIMER = ("目安です。読めるかどうかは、フォントの形・色・画面の明るさ・見る人の目で変わります。"
              "スマホに送って、実際の大きさで見て確かめてください")
SQRT2 = math.sqrt(2)


class LegibleError(ValueError):
    pass


def check_show(show_w: int) -> int:
    if not (MIN_SHOW <= show_w <= MAX_SHOW):
        raise LegibleError(f"表示する幅は {MIN_SHOW}〜{MAX_SHOW} です")
    return show_w


def scale(image_w: int, show_w: int) -> float:
    """画像の 1px が、画面で何 CSS px になるか。show_w が 0 なら等倍。"""
    check_show(show_w)
    if image_w <= 0:
        raise LegibleError("画像の幅が 0 です")
    return 1.0 if not show_w else show_w / image_w


def _runs_1d(mask: Sequence[int]) -> List[int]:
    """0/1 の並びで、1 の続く長さを、その各位置に書いた並び（0 のところは 0）。"""
    out = [0] * len(mask)
    i, n = 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            for k in range(i, j):
                out[k] = j - i
            i = j
        else:
            i += 1
    return out


def widths(alpha: bytes, w: int, h: int, diagonal: bool = True) -> List[float]:
    """色のついた画素ごとの、線の太さ（画像の px）。diagonal=False は失敗の見本（横と縦だけ）。"""
    if w * h > MAX_PIXELS:
        raise LegibleError("大きすぎるので、線の太さは調べていません")
    if len(alpha) < w * h:
        raise LegibleError("画素の数が合いません")
    m = [1 if a >= ALPHA_MIN else 0 for a in alpha[:w * h]]
    best = [math.inf if v else 0.0 for v in m]
    for y in range(h):                                   # 横
        r = _runs_1d(m[y * w:(y + 1) * w])
        for x in range(w):
            if r[x]:
                best[y * w + x] = min(best[y * w + x], r[x])
    for x in range(w):                                   # 縦
        r = _runs_1d(m[x::w])
        for y in range(h):
            if r[y]:
                best[y * w + x] = min(best[y * w + x], r[y])
    if diagonal:
        for d in range(-(h - 1), w):                     # 右下がり
            idx = [(y, y + d) for y in range(max(0, -d), min(h, w - d))]
            r = _runs_1d([m[y * w + x] for y, x in idx])
            for (y, x), v in zip(idx, r):
                if v:
                    best[y * w + x] = min(best[y * w + x], v * SQRT2)
        for s in range(0, w + h - 1):                    # 右上がり
            idx = [(y, s - y) for y in range(max(0, s - w + 1), min(h, s + 1))]
            r = _runs_1d([m[y * w + x] for y, x in idx])
            for (y, x), v in zip(idx, r):
                if v:
                    best[y * w + x] = min(best[y * w + x], v * SQRT2)
    return [b for b in best if b]


def median(values: Sequence[float]) -> float:
    v = sorted(values)
    n = len(v)
    if n == 0:
        raise LegibleError("色のついた画素がありません")
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def thin_share(ws: Sequence[float], k: float) -> float:
    """表示で MIN_LINE_PX 未満になる画素の割合。"""
    if not ws:
        return 0.0
    return sum(1 for v in ws if v * k < MIN_LINE_PX) / len(ws)


@dataclass(frozen=True)
class Result:
    name: str
    kind: str              # "文字" か "絵"
    size_px: Optional[float]    # 文字の画面での大きさ（文字のときだけ）
    line_px: Optional[float]    # ふつうの線の太さ（真ん中の値。画面での px。判定に使う）
    thin: float            # 表示で 1px 未満になる画素の割合（参考）
    small: bool
    thin_bad: bool
    note: str = ""

    @property
    def ok(self) -> bool:
        return not (self.small or self.thin_bad or self.note)


def judge(name: str, kind: str, k: float, size_px: Optional[float], ws: Optional[Sequence[float]],
          note: str = "") -> Result:
    shown_size = None if size_px is None else size_px * k
    small = shown_size is not None and shown_size < MIN_TEXT_PX
    line = thin = None
    if ws:
        line = median(ws) * k
        thin = thin_share(ws, k)
    thin_bad = line is not None and line < MIN_LINE_PX
    return Result(name, kind, shown_size, line, thin or 0.0, small, thin_bad, note)


def line(res: Result) -> str:
    head = "○ 大丈夫" if res.ok else ("△ 要確認" if res.note and not (res.small or res.thin_bad) else "× 注意")
    parts = []
    if res.size_px is not None:
        parts.append(f"文字 {res.size_px:.1f}px" + ("（11px 未満）" if res.small else ""))
    if res.line_px is not None:
        parts.append(f"線 ふつう {res.line_px:.2f}px・1px 未満 {res.thin * 100:.0f}%"
                     + ("（細い）" if res.thin_bad else ""))
    text = f"{head}：{res.kind}「{res.name}」 画面で " + "・".join(parts) if parts else f"{head}：{res.kind}「{res.name}」"
    return text + (f"。{res.note}" if res.note else "")


def summary(results: Sequence[Result], show_w: int) -> str:
    bad = sum(1 for r in results if not r.ok and (r.small or r.thin_bad))
    hold = sum(1 for r in results if r.note and not (r.small or r.thin_bad))
    where = f"幅 {show_w}px で表示" if show_w else "等倍で表示"
    return f"文字・線の大きさ（{where}）：レイヤー {len(results)} 枚（注意 {bad}・要確認 {hold}）。元の画像は変えていません"


def name_of(text: str, limit: int = 20) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[:limit] + "…"


def need_image_px(image_w: int, show_w: int, target: float = MIN_TEXT_PX) -> int:
    """画面で target px にするには、画像の中で何 px の文字にすればよいか（切り上げ）。"""
    return math.ceil(target / scale(image_w, show_w) - 1e-9)
