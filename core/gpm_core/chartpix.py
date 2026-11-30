# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-26：棒・折れ線・円のグラフを画素で描く（外の描画ライブラリは使わない。GIMP なしで動く）。

- 小さな CSV（名前,値）から、棒・折れ線・円を画素で描く
- matplotlib などの外の描画ライブラリは使わない。印刷用のきれいな図ではない
"""
from __future__ import annotations

import csv
import os
from pathlib import Path
import stat
import io
import math
from typing import Dict, List, Optional, Sequence, Tuple

from . import selectai as S

MAX_BYTES = 8_000
MAX_ROWS = 12
MAX_LABEL = 20
MAX_PIXELS = 1_000_000
MAX_SIDE = 4000
KINDS = {"bar": "棒", "line": "折れ線", "pie": "円"}
COLORS = (
    (40, 80, 160),
    (200, 80, 40),
    (40, 140, 80),
    (160, 120, 40),
    (120, 60, 140),
    (40, 120, 140),
)

NOTE = ("結果は目安です。このツールは外の描画ライブラリを使っていません。"
        "決めた値を、画素の棒や線や扇に置いただけです。"
        "印刷用のきれいな図ではありません。最後は、自分の目で確かめてください")


class ChartPixError(ValueError):
    pass


def check_size(w: int, h: int) -> Tuple[int, int]:
    w, h = int(w), int(h)
    if w < 1 or h < 1:
        raise ChartPixError("幅と高さは 1 画素以上にしてください")
    if w > MAX_SIDE or h > MAX_SIDE or w * h > MAX_PIXELS:
        raise ChartPixError(f"画像が大きすぎます（{w}×{h}、{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE} まで）")
    return w, h


def refuse_real_model(path: Optional[str] = None) -> None:
    """グラフを描くモデルは使わない。"""
    S.refuse_real_model(path)


def refuse_lib() -> None:
    raise ChartPixError("このツールは、matplotlib などの外の描画ライブラリを使いません。画素で描きます")


def naive_lib(queued: List[str]) -> None:
    """失敗の見本：外の描画ライブラリを使おうとする（実際には使わない）。"""
    queued.append("matplotlib")


def parse_kind(name: str) -> str:
    s = (name or "").strip()
    if s in KINDS:
        return s
    inv = {v: k for k, v in KINDS.items()}
    if s in inv:
        return inv[s]
    raise ChartPixError("種類は、棒・折れ線・円のどれかにしてください")



def read_csv_text(path: str) -> str:
    """表を読む。リンクは開かない。8KB を超えるファイルは、中を全部読む前に断る。"""
    p = Path(path) if not isinstance(path, Path) else path
    try:
        st = os.lstat(p)
    except OSError:
        raise ChartPixError("表のファイルは、リンクではない、ふつうのファイルを選んでください") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise ChartPixError("表のファイルは、リンクではない、ふつうのファイルを選んでください")
    if st.st_size > MAX_BYTES:
        raise ChartPixError(f"表が大きすぎます（{MAX_BYTES // 1000}KB まで）")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(p, flags)
    except OSError:
        raise ChartPixError("表のファイルは、リンクではない、ふつうのファイルを選んでください") from None
    try:
        chunks: List[bytes] = []
        n = 0
        while True:
            buf = os.read(fd, 4096)
            if not buf:
                break
            n += len(buf)
            if n > MAX_BYTES:
                raise ChartPixError(f"表が大きすぎます（{MAX_BYTES // 1000}KB まで）")
            chunks.append(buf)
    finally:
        os.close(fd)
    return b"".join(chunks).decode("utf-8-sig")


def parse_csv(text: str) -> List[Dict[str, object]]:
    if text is None:
        raise ChartPixError("表のファイルを選んでください")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ChartPixError(f"表が大きすぎます（{MAX_BYTES // 1000}KB まで）")
    raw = text[1:] if text.startswith("\ufeff") else text
    rows = list(csv.reader(io.StringIO(raw, newline="")))
    if not rows:
        raise ChartPixError("表が空です")
    head = [c.strip() for c in rows[0]]
    if head[:2] != ["名前", "値"]:
        raise ChartPixError("表の先頭は「名前,値」にしてください")
    out: List[Dict[str, object]] = []
    for row in rows[1:]:
        if not row or all(not str(c).strip() for c in row):
            continue
        while len(row) < 2:
            row.append("")
        name = str(row[0]).strip()
        val = str(row[1]).strip()
        if not name:
            raise ChartPixError("名前が空の行があります")
        if len(name) > MAX_LABEL:
            raise ChartPixError(f"名前が長すぎます（{MAX_LABEL} 文字まで）")
        if name[:1] in "=+@-":
            raise ChartPixError("名前の先頭に、表の式になる記号は書けません")
        try:
            v = float(val)
        except ValueError:
            raise ChartPixError("値は数にしてください") from None
        if not math.isfinite(v) or v < 0:
            raise ChartPixError("値は 0 以上の有限の数にしてください")
        out.append({"name": name, "value": v})
        if len(out) > MAX_ROWS:
            raise ChartPixError(f"行が多すぎます（{MAX_ROWS} 件まで）")
    if not out:
        raise ChartPixError("値の行がありません")
    if all(r["value"] == 0 for r in out):
        raise ChartPixError("値がすべて 0 です。どれかは 0 より大きくしてください")
    return out


def _put(buf: bytearray, w: int, h: int, x: int, y: int, rgb, a: int = 255) -> None:
    if 0 <= x < w and 0 <= y < h:
        i = (y * w + x) * 4
        buf[i:i + 4] = bytes((rgb[0], rgb[1], rgb[2], a))


def _hline(buf, w, h, x0, x1, y, rgb, a=255):
    if y < 0 or y >= h:
        return
    if x0 > x1:
        x0, x1 = x1, x0
    for x in range(max(0, x0), min(w, x1 + 1)):
        _put(buf, w, h, x, y, rgb, a)


def _vline(buf, w, h, x, y0, y1, rgb, a=255):
    if x < 0 or x >= w:
        return
    if y0 > y1:
        y0, y1 = y1, y0
    for y in range(max(0, y0), min(h, y1 + 1)):
        _put(buf, w, h, x, y, rgb, a)


def _line(buf, w, h, x0, y0, x1, y1, rgb, a=255):
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx - dy
    x, y = x0, y0
    for _ in range(dx + dy + 1):
        _put(buf, w, h, x, y, rgb, a)
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def draw(kind: str, rows: Sequence[Dict[str, object]], w: int, h: int) -> bytes:
    kind = parse_kind(kind)
    check_size(w, h)
    bg = (245, 245, 245)
    axis = (80, 80, 80)
    buf = bytearray([bg[0], bg[1], bg[2], 255] * (w * h))
    if kind == "pie":
        total = sum(float(r["value"]) for r in rows)
        cx, cy = w // 2, h // 2
        rad = max(1, min(w, h) // 2 - 4)
        # 画素ごとに角度を見て塗る
        acc = 0.0
        cuts = []
        for i, r in enumerate(rows):
            acc += float(r["value"]) / total
            cuts.append((acc, COLORS[i % len(COLORS)]))
        for y in range(h):
            for x in range(w):
                dx, dy = x - cx, y - cy
                if dx * dx + dy * dy > rad * rad:
                    continue
                ang = (math.atan2(dy, dx) + math.pi / 2) % (2 * math.pi)
                t = ang / (2 * math.pi)
                col = cuts[-1][1]
                for cut, c in cuts:
                    if t <= cut + 1e-12:
                        col = c
                        break
                _put(buf, w, h, x, y, col)
        return bytes(buf)
    left, top, right, bottom = 16, 8, 8, 16
    x0, y0, x1, y1 = left, top, w - 1 - right, h - 1 - bottom
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ChartPixError("描く領域が小さすぎます。幅と高さを大きくしてください")
    _hline(buf, w, h, x0, x1, y1, axis)
    _vline(buf, w, h, x0, y0, y1, axis)
    mx = max(float(r["value"]) for r in rows) or 1.0
    n = len(rows)
    if kind == "bar":
        slot = (x1 - x0) / n
        bw = max(1, int(slot * 0.6))
        for i, r in enumerate(rows):
            bh = max(1, int((y1 - y0) * (float(r["value"]) / mx))) if r["value"] else 0
            if bh <= 0:
                continue
            cx = int(x0 + slot * (i + 0.5))
            xa, xb = cx - bw // 2, cx - bw // 2 + bw - 1
            ya, yb = y1 - bh, y1 - 1
            col = COLORS[i % len(COLORS)]
            for y in range(ya, yb + 1):
                _hline(buf, w, h, xa, xb, y, col)
    else:
        pts = []
        for i, r in enumerate(rows):
            if n == 1:
                x = (x0 + x1) // 2
            else:
                x = int(x0 + (x1 - x0) * i / (n - 1))
            y = y1 - int((y1 - y0) * (float(r["value"]) / mx))
            pts.append((x, y))
        col = COLORS[0]
        for i in range(len(pts) - 1):
            _line(buf, w, h, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], col)
        for x, y in pts:
            for dy in range(-1, 2):
                for dx in range(-1, 2):
                    _put(buf, w, h, x + dx, y + dy, col)
    return bytes(buf)


def describe(kind: str, rows: Sequence[Dict[str, object]], w: int, h: int) -> str:
    kind = parse_kind(kind)
    names = "、".join(str(r["name"]) for r in rows[:8])
    return (f"{KINDS[kind]}グラフ {len(rows)} 件（{w}×{h}、{names}"
            f"{'…' if len(rows) > 8 else ''}）。外の描画ライブラリは使わない")
