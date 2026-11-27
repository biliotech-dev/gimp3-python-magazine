# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""漫画の原稿の「2 階調チェック」（白と黒のほかの画素を探す）の計算（core.check）。標準ライブラリだけで動く。

ステップ2-14 で使う。GIMP の中で画素を読む・印を描く処理は、プラグインの側に置く。

- 画素を R'G'B' u8 で受け取り、黒（0）・白（255）・グレー（R=G=B でそのほか）・色（R・G・B がそろわない）に分ける
- 「ほぼ黒・ほぼ白とみなす幅」（0〜32。最初は 0）を決められる。色の判定にも同じ幅を使う
- グレーや色があったマス（MARK_CELL px 四方）を覚えて、印を描く場所にする
- 直さない。白か黒かに変えると、線の太さやトーンが変わることがあるので、決めるのは人（T17）
- 解像度が 600・1200dpi でなければ知らせる（モノクロ 2 階調の、多くの印刷所の目安）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Set, Tuple

MAX_TOL = 32
MARK_CELL = 48              # 印をつけるマスの大きさ（px）
GOOD_DPI = (600, 1200)
MAX_FILES = 300             # フォルダをまとめて調べるときの上限
SCAN_EXTS = {".png", ".tif", ".tiff", ".bmp"}   # 原稿として調べる形式（JPEG は、にじみでグレーが出るので別に知らせる）


class MangaError(ValueError):
    """設定が決まりに合わないときのエラー。"""


def check_tol(t) -> int:
    if isinstance(t, bool) or not isinstance(t, int) or not 0 <= t <= MAX_TOL:
        raise MangaError(f"ほぼ黒・ほぼ白とみなす幅は 0〜{MAX_TOL} です")
    return t


def _table(tol: int) -> bytes:
    """0〜255 の値を、0（黒）・1（白）・2（グレー）にする表。"""
    return bytes(0 if v <= tol else 1 if v >= 255 - tol else 2 for v in range(256))


@dataclass
class Scan:
    width: int
    height: int
    tol: int = 0
    black: int = 0
    white: int = 0
    gray: int = 0
    color: int = 0
    cells: Set[Tuple[int, int]] = field(default_factory=set)
    _t: bytes = field(default=b"", repr=False)

    def __post_init__(self):
        check_tol(self.tol)
        self._t = _table(self.tol)

    def add_rows(self, rgb: bytes, y0: int) -> None:
        """R'G'B' u8 で、幅 width の行を何行か受け取って数える。y0 はその最初の行の番号。"""
        w3 = self.width * 3
        if len(rgb) % w3:
            raise MangaError("画素の数が合いません")
        t, tol = self._t, self.tol
        for k in range(len(rgb) // w3):
            row = rgb[k * w3:(k + 1) * w3]
            r, g, b = row[0::3], row[1::3], row[2::3]
            y = y0 + k
            if r == g == b:                    # 灰色だけの行（ほとんどの行）は、まとめて数える
                cls = r.translate(t)
                self.black += cls.count(0)
                self.white += cls.count(1)
                ng = cls.count(2)
                if ng:
                    self.gray += ng
                    self._mark(cls, y, 2)
                continue
            flags = bytearray(r.translate(t))
            for x in range(self.width):
                rv, gv, bv = r[x], g[x], b[x]
                if max(rv, gv, bv) - min(rv, gv, bv) > tol:
                    flags[x] = 3
            self.black += flags.count(0)
            self.white += flags.count(1)
            ng, nc = flags.count(2), flags.count(3)
            self.gray += ng
            self.color += nc
            if ng:
                self._mark(bytes(flags), y, 2)
            if nc:
                self._mark(bytes(flags), y, 3)

    def _mark(self, cls: bytes, y: int, v: int) -> None:
        cy = y // MARK_CELL
        for cx in range(0, (self.width + MARK_CELL - 1) // MARK_CELL):
            if (cx, cy) not in self.cells and v in cls[cx * MARK_CELL:(cx + 1) * MARK_CELL]:
                self.cells.add((cx, cy))

    @property
    def total(self) -> int:
        return self.black + self.white + self.gray + self.color

    def verdict(self) -> str:
        if self.gray and self.color:
            return "グレーと色がある"
        if self.gray:
            return "グレーがある"
        if self.color:
            return "色がある"
        return "白と黒だけ"

    def runs(self) -> List[Tuple[int, int, int, int]]:
        """印をつけるマスを、横につながる長方形 (x, y, w, h)（px）にまとめる。"""
        out = []
        rows = {}
        for cx, cy in self.cells:
            rows.setdefault(cy, []).append(cx)
        for cy in sorted(rows):
            xs = sorted(rows[cy])
            start = prev = xs[0]
            for cx in xs[1:] + [None]:
                if cx is not None and cx == prev + 1:
                    prev = cx
                    continue
                x, y = start * MARK_CELL, cy * MARK_CELL
                out.append((x, y, min((prev + 1) * MARK_CELL, self.width) - x,
                            min(MARK_CELL, self.height - y)))
                if cx is not None:
                    start = prev = cx
        return out


def dpi_note(dpi: Optional[float]) -> Optional[str]:
    if dpi is None:
        return "解像度が分かりません。モノクロ 2 階調は 600 か 1200dpi が、多くの印刷所の目安です"
    if round(dpi) not in GOOD_DPI:
        return f"解像度は {dpi:.0f}dpi です。モノクロ 2 階調は 600 か 1200dpi が、多くの印刷所の目安です"
    return None


def share(n: int, total: int) -> str:
    """割合を見せる。0 でなければ、0.01% 未満でも「0.01% 未満」と出す（0% に見せない）。"""
    if n == 0:
        return "0%"
    p = 100.0 * n / max(1, total)
    return "0.01% 未満" if p < 0.01 else f"{p:.2f}%"


def describe(s: Scan) -> str:
    text = f"{s.verdict()}（黒 {share(s.black, s.total)}・白 {share(s.white, s.total)}"
    if s.gray:
        text += f"・グレー {s.gray:,} 画素（{share(s.gray, s.total)}）"
    if s.color:
        text += f"・色 {s.color:,} 画素（{share(s.color, s.total)}）"
    text += "）"
    if s.cells:
        text += f"。印をつけたマス {len(s.cells)} か所"
    return text


REPORT_HEADER = ["ファイル", "結果", "グレーの画素", "色の画素", "印をつけたマス", "解像度(dpi)", "注意", "印の画像"]
