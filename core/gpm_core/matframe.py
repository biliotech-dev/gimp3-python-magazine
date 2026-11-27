# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""額装プレビュー（マットと額をつけた見本の画像）の計算（core.platform）。標準ライブラリだけで動く。
ステップ2-15 で使う。

考え方
- 額の大きさは「額に入るマットの外寸」で選ぶ。写真の六つ切・四つ切・大四つ切は、富士フイルムの写真プリントの
  仕上がりの大きさ（2026-11-17 に確認）。額の店やメーカーで寸法が違うことがあるので、mm で入れることもできる
- マットの窓は、写真より少し小さく開ける（写真のふちにマットを重ねる）。重ねる幅は最初 3mm（0〜10mm）
- 窓は、写真の縦横の比のまま、マットの幅（いちばん狭いところ）を残して、できるだけ大きくする
- 「下を広く」を選ぶと、下のマットを上の 1.2 倍にする（下辺広め。ボトムウェイト）
- 長さは全部 mm で計算する。px にするときは、端の位置を 1 回だけ丸める（幅を別々に丸めると、合計がずれる。ステップ2-12）
- 写真を何 mm で印刷すればよいか（窓＋重ねる幅）と、そのときの解像度（dpi）を見せる
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

MM_PER_INCH = 25.4
# 額に入るマットの外寸（mm、短い辺×長い辺）。写真のサイズの名前は、富士フイルムの写真プリントの仕上がりの大きさ。
FRAMES = {
    "6giri": (203.0, 254.0, "六つ切（203x254mm）"),
    "4giri": (254.0, 305.0, "四つ切（254x305mm）"),
    "dai4giri": (279.0, 356.0, "大四つ切（279x356mm）"),
    "a4": (210.0, 297.0, "A4（210x297mm）"),
    "a3": (297.0, 420.0, "A3（297x420mm）"),
    "custom": (0.0, 0.0, "mm で入れる"),
}
ORIENTS = ("auto", "portrait", "landscape")
ORIENT_NAMES = {"auto": "写真に合わせる", "portrait": "縦", "landscape": "横"}
PREVIEWS = (1200, 1600, 2400)            # 見本の画像の長い辺（px）
BOTTOM_WEIGHT = 1.2                      # 「下を広く」のとき、下のマットは上の何倍か
MAX_SIDE = 12000                         # 元の画像の縦横の上限
GOOD_DPI = 300                           # 富士フイルムの「入稿に適したデータサイズ」は、どのサイズも約 300dpi
SLANT = 2.0                              # マットの幅が、広いほうが狭いほうの何倍をこえたら知らせるか


class MatFrameError(ValueError):
    """設定が決まりに合わないときのエラー。"""


@dataclass
class Plan:
    frame_w: float          # マットの外寸（mm。向きを合わせたあと）
    frame_h: float
    border: float           # 額のふちの幅（mm）
    win_x: float            # 窓の位置と大きさ（マットの左上から。mm）
    win_y: float
    win_w: float
    win_h: float
    overlap: float          # 写真に重ねる幅（mm）
    print_w: float          # 写真を印刷する大きさ（mm）＝窓＋重ねる幅 × 2
    print_h: float
    dpi: float              # その大きさで印刷したときの解像度
    landscape: bool
    label: str

    @property
    def mats(self) -> Tuple[float, float, float, float]:
        """マットの幅（上, 下, 左, 右）。mm。"""
        return (self.win_y, self.frame_h - self.win_y - self.win_h,
                self.win_x, self.frame_w - self.win_x - self.win_w)


def check_mm(name: str, v, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
        raise MatFrameError(f"{name}は {lo:g}〜{hi:g}mm です")
    return float(v)


def frame_size(key: str, custom_w: float = 0.0, custom_h: float = 0.0) -> Tuple[float, float, str]:
    """額に入るマットの外寸（短い辺, 長い辺, 名前）。"""
    if key not in FRAMES:
        raise MatFrameError("額の大きさが正しくありません")
    if key != "custom":
        a, b, label = FRAMES[key]
        return a, b, label
    w = check_mm("マットの外寸（横）", custom_w, 50, 1200)
    h = check_mm("マットの外寸（縦）", custom_h, 50, 1200)
    a, b = sorted((w, h))
    return a, b, f"{a:g}x{b:g}mm"


def make_plan(src_w: int, src_h: int, frame: str = "4giri", orient: str = "auto", mat: float = 40.0,
              overlap: float = 3.0, border: float = 20.0, bottom: bool = False,
              custom_w: float = 0.0, custom_h: float = 0.0) -> Plan:
    if not (isinstance(src_w, int) and isinstance(src_h, int) and 1 <= src_w <= MAX_SIDE and 1 <= src_h <= MAX_SIDE):
        raise MatFrameError(f"元の画像の縦横は {MAX_SIDE}px までです")
    if orient not in ORIENTS:
        raise MatFrameError("額の向きが正しくありません")
    mat = check_mm("マットの幅", mat, 5, 200)
    overlap = check_mm("写真に重ねる幅", overlap, 0, 10)
    border = check_mm("額のふちの幅", border, 3, 80)
    a, b, label = frame_size(frame, custom_w, custom_h)
    landscape = (src_w > src_h) if orient == "auto" else (orient == "landscape")
    fw, fh = (b, a) if landscape else (a, b)
    k = BOTTOM_WEIGHT if bottom else 1.0
    room_w, room_h = fw - 2 * mat, fh - (1 + k) * mat
    if room_w <= 2 * overlap or room_h <= 2 * overlap:
        raise MatFrameError("マットの幅が広すぎて、窓が開けられません。マットの幅を狭くしてください")
    s = min(room_w / src_w, room_h / src_h)              # 写真の比のまま、入るだけ大きく
    ww, wh = src_w * s, src_h * s
    wx = (fw - ww) / 2
    wy = (fh - wh) / (1 + k)                             # 上：下 ＝ 1：k
    pw, ph = ww + 2 * overlap, wh + 2 * overlap
    dpi = src_w / (pw / MM_PER_INCH)
    return Plan(fw, fh, border, wx, wy, ww, wh, overlap, pw, ph, dpi, landscape, label)


def edges_px(p: Plan, long_px: int) -> dict:
    """見本の画像の px。端の位置（全体の左上から mm）を 1 回だけ丸めるので、幅を足しても全体とずれない。"""
    if long_px not in PREVIEWS:
        raise MatFrameError("見本の大きさが正しくありません")
    tw, th = p.frame_w + 2 * p.border, p.frame_h + 2 * p.border
    f = long_px / max(tw, th)

    def r(mm: float) -> int:
        return round(mm * f)

    b = p.border
    W, H = r(tw), r(th)
    mat = (r(b), r(b), r(b + p.frame_w), r(b + p.frame_h))                       # 左, 上, 右, 下（右と下は含まない）
    win = (r(b + p.win_x), r(b + p.win_y), r(b + p.win_x + p.win_w), r(b + p.win_y + p.win_h))
    photo = (r(b + p.win_x - p.overlap), r(b + p.win_y - p.overlap),
             r(b + p.win_x + p.win_w + p.overlap), r(b + p.win_y + p.win_h + p.overlap))
    return {"size": (W, H), "mat": mat, "win": win, "photo": photo, "px_per_mm": f}


def notes(p: Plan, src_w: int, src_h: int) -> List[str]:
    out = []
    top, bottom, left, right = p.mats
    side, tb = min(left, right), min(top, bottom)
    wide, narrow = max(side, tb), min(side, tb)
    if narrow > 0 and wide / narrow > SLANT:
        which = "左右" if side > tb else "上下"
        out.append(f"写真と額の形がちがうので、{which}のマットが広くなります（{wide:.0f}mm と {narrow:.0f}mm）。"
                   "額の向きか大きさを変えると、そろいます")
    if (src_w > src_h) != p.landscape and src_w != src_h:
        out.append("写真と額の向きがちがいます。写真が小さく入ります")
    if p.dpi < GOOD_DPI:
        out.append(f"この大きさで印刷すると {p.dpi:.0f}dpi です（目安 {GOOD_DPI}dpi）。近くで見ると、ぼやけることがあります")
    if p.overlap == 0:
        out.append("写真に重ねる幅が 0mm です。少しずれただけで、窓のふちから写真の外がのぞきます")
    return out


def describe(p: Plan) -> str:
    top, bottom, left, right = p.mats
    return (f"額 {p.label}（{'横' if p.landscape else '縦'}）・窓 {p.win_w:.1f}x{p.win_h:.1f}mm・"
            f"マットの幅 上 {top:.1f}・下 {bottom:.1f}・左右 {left:.1f}mm")


def print_note(p: Plan) -> str:
    return (f"写真は {p.print_w:.1f}x{p.print_h:.1f}mm で印刷します（窓より {p.overlap:g}mm ずつ大きく。"
            f"ふちの {p.overlap:g}mm はマットに隠れます）。そのときの解像度 {p.dpi:.0f}dpi")


def check_color(s, what: str = "色") -> str:
    from .text import check_color as _c
    try:
        return _c(s)
    except ValueError:
        raise MatFrameError(f"{what}は #RRGGBB の形（例：#F5F3EE）で書いてください") from None


def out_name(stem: Optional[str]) -> str:
    from .safety import safe_filename
    """「名前-frame.png」。名前が分からない画像（まだ保存していない）は「frame.png」。"""
    if not stem:
        return "frame.png"
    return safe_filename(stem, default="frame")[:60] + "-frame.png"
