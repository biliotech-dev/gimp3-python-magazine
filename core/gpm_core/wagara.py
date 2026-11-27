# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""和柄（麻の葉・青海波・市松）を、数式で 1 枚のつなぎ目のないタイルにする部品（core.platform）。

- 形（線・円・四角）の座標だけをここで計算する。線を引く・円を塗るのは GIMP（アンチエイリアスつき）
- タイルの縦横は整数の画素にする。麻の葉は、三角の高さを「タイルの高さ ÷ 2」に合わせて少しだけ縦に縮め、
  上下・左右につないだときに線がずれないようにする（√3 は整数にならないため）
- 大きさ・線の太さ・画像の大きさには上限がある。色は #RRGGBB だけ
"""
from __future__ import annotations

import math
import re
from typing import List, Tuple

PATTERNS = {"asanoha": "麻の葉", "seigaiha": "青海波", "ichimatsu": "市松"}
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
SIZE = (16, 256)          # 柄の大きさ（タイルの横幅、画素。偶数にそろえる）
LINE = (1, 12)            # 線の太さ（麻の葉）
CANVAS = (64, 3000)       # 見本の画像の横・縦
RINGS = (2, 6)            # 青海波の輪の数
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")

Point = Tuple[float, float]
Segment = Tuple[Point, Point]


class WagaraError(ValueError):
    pass


def _int_in(v, lo, hi, label) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise WagaraError(f"{label}は {lo}〜{hi} です")
    return v


def check_pattern(p) -> str:
    if p not in PATTERNS:
        raise WagaraError("柄の選び方がちがいます")
    return p


def check_size(s) -> int:
    s = _int_in(s, SIZE[0], SIZE[1], "柄の大きさ")
    return s - s % 2


def check_line(w) -> int:
    return _int_in(w, LINE[0], LINE[1], "線の太さ")


def check_rings(n) -> int:
    return _int_in(n, RINGS[0], RINGS[1], "輪の数")


def check_canvas(w, h) -> Tuple[int, int]:
    return _int_in(w, CANVAS[0], CANVAS[1], "見本の横幅"), _int_in(h, CANVAS[0], CANVAS[1], "見本の高さ")


def check_color(c) -> str:
    if not isinstance(c, str) or not _HEX.fullmatch(c):
        raise WagaraError(f"色は #RRGGBB の形で書いてください：{str(c)[:20]!r}")
    return c.upper()


def tile_size(pattern: str, s: int) -> Tuple[int, int]:
    """タイルの（横, 縦）。麻の葉の縦は s×√3 にいちばん近い偶数。"""
    check_pattern(pattern)
    s = check_size(s)
    if pattern == "asanoha":
        return s, 2 * round(s * math.sqrt(3) / 2)
    if pattern == "seigaiha":
        return s, s // 2
    return s, s


def naive_asanoha_height(s: int) -> float:
    """失敗の例：本当の三角の高さで描いたときの、上下のくり返しの長さ（整数にならない）。"""
    return s * math.sqrt(3)


def asanoha_segments(s: int, h: float, w_tile: int = None, h_tile: int = None) -> List[Segment]:
    """麻の葉の線。三角の格子（横 s、1 段の高さ h/2）の辺と、各三角の頂点から重心への線。
    タイル（w_tile×h_tile）からはみ出す分も 1 段ずつ多めに返す（つなぎ目で線が切れないように）。"""
    w_tile = w_tile or s
    h_tile = h_tile or math.ceil(h)
    hh = h / 2
    rows = math.ceil(h_tile / hh) + 2
    cols = math.ceil(w_tile / s) + 2
    seen, out = set(), []

    def add(a, b):
        key = tuple(sorted((tuple(round(v, 6) for v in a), tuple(round(v, 6) for v in b))))
        if key not in seen:
            seen.add(key)
            out.append((a, b))

    def pt(i, j):
        return (i * s + (j % 2) * s / 2, j * hh)

    for j in range(-1, rows):
        for i in range(-2, cols):
            a, b = pt(i, j), pt(i + 1, j)
            # 上の段の点（j+1 段）。j が偶数なら右に半分ずれる
            c = (a[0] + s / 2, (j + 1) * hh)
            d = (b[0] + s / 2, (j + 1) * hh)
            for tri in ((a, b, c), (b, d, c)):
                g = (sum(p[0] for p in tri) / 3, sum(p[1] for p in tri) / 3)
                for k in range(3):
                    add(tri[k], tri[(k + 1) % 3])
                    add(tri[k], g)
    return out


def seigaiha_circles(s: int, rings: int, w_tile: int = None, h_tile: int = None):
    """青海波の円。（中心x, 中心y, 半径, 色の番号 0=柄 1=地）を、描く順（上の段から）に返す。
    1 つのうろこは半径 R=s/2。段は R/2 ずつ下がり、1 段ごとに R だけ横にずれる。"""
    s = check_size(s)
    rings = check_rings(rings)
    w_tile = w_tile or s
    h_tile = h_tile or s // 2
    R = s / 2
    out = []
    rows = math.ceil(h_tile / (R / 2)) + 4
    for k in range(-3, rows):                  # 上に 2 段多く描く（ふちのぼかしが、下の段と同じ重なりになるように）
        cy = k * R / 2
        for i in range(-1, math.ceil(w_tile / s) + 2):
            cx = i * s + (k % 2) * R
            if cx + R <= 0 or cx - R >= w_tile or cy + R <= 0 or cy - R >= h_tile:
                continue                       # タイルにかからない円は入れない
            for n in range(2 * rings):
                out.append((cx, cy, round(R * (2 * rings - n) / (2 * rings), 6), n % 2))   # 40.00000000000001 にしない
    return out


def ichimatsu_squares(s: int):
    """市松の、柄の色の四角（x, y, 一辺）。地の色はタイル全体。"""
    s = check_size(s)
    return [(0, 0, s // 2), (s // 2, s // 2, s // 2)]


def tile_canvas(tile: bytes, tw: int, th: int, w: int, h: int, bpp: int = 4) -> bytes:
    """タイルを左上から並べて、w×h の画素にする（はしは途中で切れる）。"""
    if len(tile) != tw * th * bpp:
        raise WagaraError("タイルの画素の数が合いません")
    w, h = check_canvas(w, h)
    rows = []
    for y in range(th):
        line = tile[y * tw * bpp:(y + 1) * tw * bpp]
        rows.append((line * (w // tw + 1))[:w * bpp])
    return b"".join(rows[y % th] for y in range(h))


def seam_error(top: bytes, bottom: bytes, tol: int = 24) -> int:
    """つなぎ目のずれ：上のふちの 1 行と、その次に来るはずの 1 行で、色が tol より違う画素の数。"""
    n = 0
    for i in range(0, min(len(top), len(bottom)), 4):
        if max(abs(top[i + k] - bottom[i + k]) for k in range(3)) > tol:
            n += 1
    return n


def file_names(pattern: str, s: int, w: int, h: int) -> Tuple[str, str]:
    tw, th = tile_size(pattern, s)
    return f"wagara-{pattern}-tile-{tw}x{th}.png", f"wagara-{pattern}-{w}x{h}.png"


def describe(pattern: str, s: int, w: int, h: int, fg: str, bg: str) -> str:
    tw, th = tile_size(pattern, s)
    return (f"{PATTERNS[pattern]}：タイル {tw}×{th}、見本 {w}×{h}、柄の色 {check_color(fg)}・地の色 {check_color(bg)}")


FMT = "R'G'B'A u8"


def draw(pattern: str, s: int, line: int, rings: int, fg: str, bg: str,
         w: int = None, h: int = None, antialias: bool = True, period: float = None):
    """GIMP の中でだけ使う。柄を w×h（既定はタイル 1 枚）の新しい画像に描いて返す。
    period は麻の葉のくり返しの縦の長さ（失敗の例を見せるときだけ変える）。"""
    import gi
    gi.require_version("Gimp", "3.0")
    gi.require_version("Gegl", "0.4")
    from gi.repository import Gegl, Gimp

    tw, th = tile_size(pattern, s)
    s = check_size(s)
    w, h = w or tw, h or th
    fg, bg = check_color(fg), check_color(bg)
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    layer = Gimp.Layer.new(img, PATTERNS[pattern], w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    Gimp.context_push()
    try:
        Gimp.context_set_antialias(antialias)
        Gimp.context_set_foreground(Gegl.Color.new(fg))
        Gimp.context_set_background(Gegl.Color.new(bg))
        layer.edit_fill(Gimp.FillType.BACKGROUND)
        if pattern == "asanoha":
            path = Gimp.Path.new(img, "麻の葉の線")
            for a, b in asanoha_segments(s, period or th, w, h):
                path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER,
                                            [a[0], a[1]] * 3 + [b[0], b[1]] * 3, False)
            img.insert_path(path, None, 0)
            Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
            Gimp.context_set_line_width(float(check_line(line)))
            layer.edit_stroke_item(path)
            img.remove_path(path)
        elif pattern == "seigaiha":
            for cx, cy, r, c in seigaiha_circles(s, rings, w, h):
                img.select_ellipse(Gimp.ChannelOps.REPLACE, cx - r, cy - r, 2 * r, 2 * r)
                if Gimp.Selection.is_empty(img):
                    continue                   # 選択範囲が空のまま塗ると、レイヤー全体が塗られてしまう
                layer.edit_fill(Gimp.FillType.FOREGROUND if c == 0 else Gimp.FillType.BACKGROUND)
        else:
            for ty in range(0, h, s):
                for tx in range(0, w, s):
                    for x, y, d in ichimatsu_squares(s):
                        img.select_rectangle(Gimp.ChannelOps.REPLACE, tx + x, ty + y, d, d)
                        layer.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
    finally:
        Gimp.context_pop()
    return img


def read_rows(img, y: int, n: int = 1) -> bytes:
    """GIMP の中でだけ使う。上から y 行目から n 行の画素（RGBA）。"""
    from gi.repository import Gegl
    layer = img.get_layers()[0]
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, y, img.get_width(), n), 1.0, FMT,
                                        Gegl.AbyssPolicy.NONE))
