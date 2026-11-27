# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""掲示物の分割印刷（A4 タイル＋のりしろ）の計算（core.layout）。標準ライブラリだけで動く。

ステップ2-12 で使う。長さは全部 mm（小数）で計算し、px にするのはプラグインの側で 1 回だけ。

考え方
- 仕上がり（ポスター）の大きさの中に、画像を切らずに入れる（真ん中に置く）
- 1 枚の紙で印刷できるのは、紙から「プリンターの余白」を四方で引いた範囲
- となりの紙とは「のりしろ」の幅だけ重ねる。紙をずらす幅＝印刷できる幅－のりしろ
- 右と下の帯がのりしろ。次の紙の左（上）の線で余白を切り落とし、のりしろの線に合わせて貼る
- 紙を並べた全体は、仕上がりより少し大きくなる。その余りは、上下・左右に半分ずつ分ける（ポスターを真ん中に置く）
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

POSTERS = {"a3": ("A3", 297.0, 420.0), "a2": ("A2", 420.0, 594.0), "a1": ("A1", 594.0, 841.0),
           "b2": ("B2（JIS）", 515.0, 728.0)}
SHEETS = {"a4": ("A4", 210.0, 297.0), "a3": ("A3", 297.0, 420.0)}
DPIS = (150, 200, 300)
MAX_PAGES = 64
MAX_SIDE = 8000
MIN_IMAGE_DPI = 150           # これより粗いと、近くで見たときにぼやけて見えやすい（目安）
LABEL_MM = 6.0                # 番号を書くのに要る、帯の太さ


class TileError(ValueError):
    """設定が決まりに合わないときのエラー。"""


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    def cut(self, o: "Box") -> Optional["Box"]:
        x0, y0 = max(self.x, o.x), max(self.y, o.y)
        x1, y1 = min(self.x + self.w, o.x + o.w), min(self.y + self.h, o.y + o.h)
        if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6:
            return None
        return Box(x0, y0, x1 - x0, y1 - y0)


@dataclass
class Tile:
    row: int
    col: int
    area: Box                  # この紙が受けもつ範囲（ポスターの中の mm）
    image: Optional[Box]       # そのうち、画像があるところ（ポスターの中の mm）
    glue_right: bool
    glue_bottom: bool
    label: str
    label_at: str              # bottom（下ののりしろ）／right（右ののりしろ）／extra_b・extra_t・extra_r（ポスターの外の下・上・右）／margin（紙の余白）


@dataclass
class Plan:
    poster: Tuple[float, float]
    sheet: Tuple[float, float]
    sheet_name: str
    landscape: bool
    margin: float
    overlap: float
    rows: int
    cols: int
    image: Box                 # ポスターの中の画像の範囲
    image_dpi: float
    spare: Tuple[float, float] = (0.0, 0.0)    # 余りの、左右・上下それぞれの幅（mm）
    tiles: List[Tile] = field(default_factory=list)

    @property
    def pages(self) -> int:
        return self.rows * self.cols


def check_number(name: str, v, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise TileError(f"{name}は {lo:g}〜{hi:g}mm にしてください")
    return float(v)


def _count(length: float, printable: float, step: float) -> int:
    if length <= printable + 1e-9:
        return 1
    return math.ceil((length - printable) / step - 1e-9) + 1


def _grid(W: float, H: float, pw: float, ph: float, ov: float) -> Tuple[int, int]:
    return _count(W, pw, pw - ov), _count(H, ph, ph - ov)


def make_plan(src_w: int, src_h: int, poster: str = "a2", sheet: str = "a4", orient: str = "auto",
              overlap: float = 10.0, margin: float = 5.0) -> Plan:
    if not (1 <= src_w <= MAX_SIDE and 1 <= src_h <= MAX_SIDE):
        raise TileError(f"画像の縦横は {MAX_SIDE}px までです")
    if poster not in POSTERS:
        raise TileError("仕上がりの大きさが正しくありません")
    if sheet not in SHEETS:
        raise TileError("印刷する紙が正しくありません")
    if orient not in ("auto", "portrait", "landscape"):
        raise TileError("紙の向きが正しくありません")
    overlap = check_number("のりしろ", overlap, 0, 30)
    margin = check_number("プリンターの余白", margin, 0, 20)
    _, a, b = POSTERS[poster]
    W, H = (b, a) if src_w > src_h else (a, b)          # ポスターの向きは、画像に合わせる
    _, sw, sh = SHEETS[sheet]
    if W * H < sw * sh * 1.01:
        raise TileError("仕上がりが、印刷する紙より大きくありません。ふつうに 1 枚で印刷してください")
    choices = []
    for land in (False, True):
        if orient != "auto" and land != (orient == "landscape"):
            continue
        pw_, ph_ = (sh, sw) if land else (sw, sh)
        pw, ph = pw_ - 2 * margin, ph_ - 2 * margin
        if overlap * 2 >= min(pw, ph):
            raise TileError("のりしろが広すぎます（印刷できる幅の半分より小さくしてください）")
        cols, rows = _grid(W, H, pw, ph, overlap)
        choices.append((cols * rows, land, cols, rows, pw, ph, pw_, ph_))
    pages, land, cols, rows, pw, ph, pw_, ph_ = min(choices, key=lambda t: (t[0], t[1]))
    if pages > MAX_PAGES:
        raise TileError(f"{pages} 枚になります。{MAX_PAGES} 枚までにしてください")
    k = min(W / src_w, H / src_h)
    iw, ih = src_w * k, src_h * k
    img = Box((W - iw) / 2, (H - ih) / 2, iw, ih)
    plan = Plan((W, H), (pw_, ph_), SHEETS[sheet][0], land, margin, overlap, rows, cols, img,
                src_w / (iw / 25.4))
    sx, sy = pw - overlap, ph - overlap
    ex = (pw + (cols - 1) * sx - W) / 2           # 余りを、左右に半分ずつ
    ey = (ph + (rows - 1) * sy - H) / 2           # 上下に半分ずつ
    plan.spare = (ex, ey)
    n = rows * cols
    for r in range(rows):
        for c in range(cols):
            area = Box(c * sx - ex, r * sy - ey, pw, ph)
            gr, gb = c < cols - 1, r < rows - 1
            if gb and overlap >= LABEL_MM:
                at = "bottom"
            elif gr and overlap >= LABEL_MM:
                at = "right"
            elif area.y + area.h - H >= LABEL_MM:
                at = "extra_b"
            elif -area.y >= LABEL_MM:
                at = "extra_t"
            elif area.x + area.w - W >= LABEL_MM:
                at = "extra_r"
            else:
                at = "margin"
            plan.tiles.append(Tile(r, c, area, area.cut(img), gr, gb, f"{r + 1}-{c + 1} / {n}", at))
    return plan


def spare_px(plan: Plan, dpi: float) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    """余りを px にする（(左, 右), (上, 下)）。

    左右（上下）を別々に丸めると、合計が 1px ずれることがある。そこで、紙を並べた全体の px から
    ポスターの px を引いた残りを、まとめて分ける。割り切れない 1px は、いつも右（下）に足す。
    左＋ポスター＋右 は、紙を並べた全体の px とぴったり同じになる。
    """
    f = dpi / 25.4
    out = []
    for n, sheet, poster in ((plan.cols, plan.sheet[0], plan.poster[0]), (plan.rows, plan.sheet[1], plan.poster[1])):
        size = sheet - 2 * plan.margin
        total = tile_px(plan, n - 1, dpi, sheet) + round(size * f) - round(poster * f)
        a = total // 2                              # 割り切れない 1px は、右（下）へ
        out.append((a, total - a))
    return out[0], out[1]


def tile_px(plan: Plan, i: int, dpi: float, sheet: float) -> int:
    """i 番めの列（行）の紙が受けもつ範囲の始まり（紙を並べた全体の左（上）からの px）。"""
    step = sheet - 2 * plan.margin - plan.overlap
    return round(i * step * dpi / 25.4)


def notes(plan: Plan) -> List[str]:
    out = []
    if plan.overlap < 5:
        out.append("のりしろが 5mm より狭いと、少しずれただけで白いすき間が出やすくなります")
    if plan.margin < 3:
        out.append("多くのプリンターは、紙の端の数 mm を印刷できません。余白をプリンターの説明書で確かめてください")
    if plan.image_dpi < MIN_IMAGE_DPI:
        out.append(f"画像の細かさが {plan.image_dpi:.0f}dpi です（目安 {MIN_IMAGE_DPI}dpi）。"
                   "近くで見るとぼやけます。大きな画像を使うか、仕上がりを小さくしてください")
    if any(t.label_at == "margin" for t in plan.tiles):
        out.append("のりしろもポスターの外の白いところもない紙は、番号を紙の余白に書きます（印刷されないことがあります）")
    return out


def describe(plan: Plan) -> str:
    W, H = plan.poster
    o = "横" if plan.landscape else "縦"
    return (f"仕上がり {W:g}x{H:g}mm を {plan.sheet_name}（{o}）{plan.pages} 枚（{plan.rows} 行 × {plan.cols} 列）に分ける。"
            f"のりしろ {plan.overlap:g}mm・プリンターの余白 {plan.margin:g}mm・画像の細かさ {plan.image_dpi:.0f}dpi。"
            f"余りは左右 {plan.spare[0]:.1f}mm・上下 {plan.spare[1]:.1f}mm ずつ")
