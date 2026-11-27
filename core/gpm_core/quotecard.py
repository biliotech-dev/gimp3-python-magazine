# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""引用カード（core.layout・core.text の続き、ステップ3-52）。標準ライブラリだけで動く。

貼りつけた文から、見えない文字と改行のゆれを取り、禁則（行の頭に「、。」」を置かない）つきで折り返し、
最後の行が 1〜2 文字だけにならないように幅を少しずつせまくして、枠に収まるいちばん大きい大きさを探す。
配色は決まった 3 つか、コントラスト比 4.5 以上の 2 色。GIMP は使わない。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from . import contrast, textfit, text

SIZES = {
    "square": ("正方形 1080×1080", 1080, 1080),
    "portrait": ("縦長 1080×1350（4:5）", 1080, 1350),
    "landscape": ("横長 1600×900（16:9）", 1600, 900),
}
THEMES = {
    "paper": ("紙（生成りの地に黒い字）", "#FAF6EE", "#222222", "#B03A2E"),
    "night": ("夜（紺の地に白い字）", "#1F2A44", "#F5F5F5", "#F2C14E"),
    "mint": ("ミント（薄い緑の地に深い緑の字）", "#E6F4EF", "#1B4D3E", "#2E8B57"),
    "custom": ("自分で決める（地と字の色）", "", "", ""),
}
MODES = {"preview": "見るだけ（作らない）", "write": "作って書き出す"}
MAX_CHARS = 200
MAX_NAME = 40
MAX_FILE = 4 * 1024           # 文のファイル（UTF-8）の上限
MIN_RATIO = 4.5               # 地と字のコントラスト比（WCAG 2 の AA・ふつうの大きさ）
MARGIN = 0.09                 # 余白＝短い辺 × これ
NAME_SHARE = 0.14             # 下の、名前を書く所の高さの割合
LINE_GAP = 1.6                # 行の高さ＝文字の大きさ × これ
MIN_SIZE, MAX_SIZE = 24, 96
KEEP_SHARE = 0.6             # 自分で入れた改行だけで分けられる大きさが、いちばん大きい大きさのこれ以上なら、そちらにする
SHORT_LAST = 2                # 最後の行がこの文字数以下なら「ぶら下がり」
NARROW_STEP = 0.04            # ぶら下がりを直すとき、幅をこれずつせまくする
NARROW_TRIES = 6
_INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_SPACES = re.compile(r"[ \t\u00a0\u3000]+")


class QuoteError(ValueError):
    pass


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int


def size_of(key: str) -> Tuple[int, int]:
    if key not in SIZES:
        raise QuoteError("大きさの選び方がちがいます")
    return SIZES[key][1], SIZES[key][2]


def clean(s) -> str:
    """貼りつけた文を整える。改行は \\n に、見えない文字は取り、空白はまとめ、空の行は 1 つまで。"""
    if not isinstance(s, str):
        raise QuoteError("文は文字で書いてください")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _INVISIBLE.sub("", s)
    lines = [_SPACES.sub(" ", l).strip() for l in s.split("\n")]
    s = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    return text.check_user_text("文", s, MAX_CHARS, allow_newline=True)


def decode(data: bytes) -> str:
    """文のファイルを読む。4KB まで・UTF-8 だけ（BOM は取る）。"""
    if len(data) > MAX_FILE:
        raise QuoteError(f"文のファイルが大きすぎます（{MAX_FILE // 1024}KB まで）")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise QuoteError("文のファイルは UTF-8 で保存してください") from None


def check_name(s) -> str:
    return text.check_user_text("名前", (s or "").strip(), MAX_NAME, allow_empty=True)


def colors(theme: str, bg: str = "", fg: str = "") -> Tuple[str, str, str, float]:
    """（地, 字, 飾り, コントラスト比）。比が 4.5 より小さい組み合わせは断る。"""
    if theme not in THEMES:
        raise QuoteError("配色の選び方がちがいます")
    if theme == "custom":
        bg, fg = text.check_color(bg), text.check_color(fg)
        accent = fg
    else:
        _l, bg, fg, accent = THEMES[theme]
    r = contrast.ratio(contrast.check_color(bg, "地の色"), contrast.check_color(fg, "字の色"))
    if r < MIN_RATIO:
        raise QuoteError(f"地と字の色のコントラスト比が {contrast.shown(r)} です。{MIN_RATIO} 以上にしてください")
    return bg, fg, accent, r


def boxes(W: int, H: int) -> Tuple[Box, Box]:
    """（文の枠, 名前の枠）。"""
    m = round(min(W, H) * MARGIN)
    nh = round(H * NAME_SHARE)
    return Box(m, m, W - 2 * m, H - 2 * m - nh), Box(m, H - m - nh, W - 2 * m, nh)


def visible_len(line: str) -> int:
    """句読点・かっこを数えない文字数。"""
    return sum(1 for c in line if c not in textfit.NO_START and c not in textfit.NO_END and not c.isspace())


def is_short(lines: Sequence[str]) -> bool:
    return len(lines) >= 2 and visible_len(lines[-1]) <= SHORT_LAST


def balance(s: str, width: float, measure: Callable[[str], float]) -> Tuple[List[str], float]:
    """折り返して、最後の行が短すぎれば、幅を少しずつせまくして折り返し直す。（行, 使った幅）。"""
    lines, _ = textfit.wrap(s, width, measure)
    if not is_short(lines):
        return lines, width
    n = len(lines)
    for k in range(1, NARROW_TRIES + 1):
        w = width * (1 - NARROW_STEP * k)
        cand, _ = textfit.wrap(s, w, measure)
        if len(cand) == n and not is_short(cand):
            return cand, w
    return lines, width


def fit(s: str, box: Box, measure: Callable[[str, int], float]) -> Optional[Tuple[int, List[str], bool]]:
    """枠に収まるいちばん大きい大きさと、その行と、自分で入れた改行だけで分けたか。収まらなければ None。"""
    paras = s.split("\n")

    def wrap(size):
        return textfit.wrap(s, box.w, lambda t: measure(t, size))

    def ok(size):
        lines, broke = wrap(size)
        return not broke and len(lines) * size * LINE_GAP <= box.h and all(measure(l, size) <= box.w for l in lines)

    best, _ = textfit.search(ok, MIN_SIZE, MAX_SIZE)
    if best is None:
        return None
    if len(paras) > 1:
        keep, _ = textfit.search(lambda z: ok(z) and len(wrap(z)[0]) == len(paras), MIN_SIZE, best)
        if keep is not None and keep >= best * KEEP_SHARE:
            return keep, wrap(keep)[0], True
    lines, _w = balance(s, box.w, lambda t: measure(t, best))
    return best, lines, False


def plan(W: int, H: int, size: Optional[int], lines: Sequence[str], ratio: float, kept: bool = False) -> List[str]:
    if size is None:
        raise QuoteError(f"文が長すぎて、{MIN_SIZE}px でも収まりません。短くしてください")
    out = [f"大きさ {W}×{H}・文字 {size}px・{len(lines)} 行・コントラスト比 {contrast.shown(ratio)}"]
    out += [f"{n} 行目：{l}" for n, l in enumerate(lines, 1)]
    bad = textfit.bad_starts(list(lines))
    out.append("行の頭の「、。」」：なし" if not bad else f"行の頭の「、。」」：{bad} 行目")
    if kept:
        out.append("自分で入れた改行のところだけで、行を分けました")
    elif is_short(lines):
        out.append("最後の行が短いままです。文の区切りで改行を入れると、そろいます")
    return out
