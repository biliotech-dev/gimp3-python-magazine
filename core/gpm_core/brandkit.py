# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-39：ブランドキット（色・書体・ロゴを JSON で持ち、画像のレイヤーが外れていないかを確かめる。GIMP なしで動く部分）。

- キットは JSON だけ（eval・pickle は使わない）。知らない項目・同じ項目の 2 回書き・NaN は断る
- 色のちがいは CIE76 の ΔE（Lab の距離）で測る。目安であって、合格の印ではない
- 書体は、キットの名前と同じか、「キットの名前＋空白＋太さや斜体」なら合っているとみなす
- ロゴは、キットのファイルと同じフォルダの、名前だけ（フォルダの外は書けない）
"""
from __future__ import annotations

import html
import math
import os
import re
import stat
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import safety, strictjson
from . import text as ptext
from .strictjson import RecipeError

FORMAT = "gpm-brandkit/1"
MAX_BYTES = 64 * 1024
MAX_COLORS = 32
MAX_FONTS = 12
MAX_LOGOS = 8
MAX_NAME = 40
DEFAULT_TOLERANCE = 3.0
RGB = Tuple[int, int, int]


class KitError(ValueError):
    """キットが決まりに合わないときのエラー。"""


def _name(where: str, v, limit: int = MAX_NAME) -> str:
    try:
        s = ptext.check_user_text(where, v, limit)
    except (ptext.TextError, RecipeError) as e:
        raise KitError(str(e)) from None
    if not s.strip() or s != s.strip():
        raise KitError(f"{where} が空か、前後に空白があります")
    if any(c in s for c in '/\\<>&"'):
        raise KitError(f"{where} に / \\ < > & \" は使えません")
    return s


def hex_rgb(h: str) -> RGB:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def rgb_hex(c: RGB) -> str:
    return "#%02X%02X%02X" % tuple(c)


def validate(data) -> Dict:
    """JSON を読んだもの → キット（dict）。"""
    try:
        d = strictjson.keys("キット", data, ("format", "name", "colors"), ("fonts", "logos", "logo_words", "tolerance"))
        if d["format"] != FORMAT:
            raise KitError(f"「format」は \"{FORMAT}\" と書いてください")
        kit = {"name": _name("キットの名前", d["name"]), "colors": [], "fonts": [], "logos": [],
               "logo_words": ["ロゴ", "logo"], "tolerance": DEFAULT_TOLERANCE}
        cols = strictjson.array("colors", d["colors"], MAX_COLORS)
        if not cols:
            raise KitError("colors に色を 1 つ以上書いてください")
        seen = set()
        for i, c in enumerate(cols, 1):
            c = strictjson.keys(f"colors の {i} つめ", c, ("name", "hex"))
            n = _name(f"colors の {i} つめの name", c["name"])
            try:
                h = ptext.check_color(c["hex"]).upper()
            except ptext.TextError as e:
                raise KitError(f"colors の {i} つめ：{e}") from None
            if n in seen:
                raise KitError(f"色の名前「{n}」が 2 回あります")
            seen.add(n)
            kit["colors"].append({"name": n, "hex": h})
        for i, f in enumerate(strictjson.array("fonts", d.get("fonts", []), MAX_FONTS), 1):
            try:
                kit["fonts"].append(ptext.check_font_name(f"fonts の {i} つめ", f))
            except ptext.TextError as e:
                raise KitError(str(e)) from None
        for i, f in enumerate(strictjson.array("logos", d.get("logos", []), MAX_LOGOS), 1):
            n = _name(f"logos の {i} つめ", f, 120)
            if n in (".", "..") or n.startswith(".") or ":" in n:
                raise KitError(f"logos の {i} つめ「{n}」は使えません（キットと同じフォルダの、ファイルの名前だけ。「:」も使えません）")
            kit["logos"].append(n)
        if "logo_words" in d:
            words = strictjson.array("logo_words", d["logo_words"], 8)
            kit["logo_words"] = [_name(f"logo_words の {i} つめ", w, 20) for i, w in enumerate(words, 1)]
        if "tolerance" in d:
            t = d["tolerance"]
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0.5 <= t <= 20:
                raise KitError("tolerance（色のちがいの許し）は 0.5〜20 の数で書いてください")
            kit["tolerance"] = float(t)
        return kit
    except RecipeError as e:
        raise KitError(str(e)) from None


def load_text(text: str) -> Dict:
    try:
        return validate(strictjson.load_json_text(text, MAX_BYTES))
    except RecipeError as e:
        raise KitError(str(e).replace("レシピ", "キット")) from None


def read_kit(path) -> Dict:
    """キットのファイルを読む。リンクをたどらず、待たずに開き、ふつうのファイルかを確かめ、開いたものから読む。"""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as e:
        raise KitError(f"キットのファイルを開けません（リンクは使いません：{e.strerror}）") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise KitError("キットがふつうのファイルではありません")
        if st.st_size > MAX_BYTES:
            raise KitError(f"キットが大きすぎます（{MAX_BYTES // 1024}KB まで）")
        raw = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_BYTES:
        raise KitError(f"キットが大きすぎます（{MAX_BYTES // 1024}KB まで）")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise KitError("キットは UTF-8 の文字で書いてください") from None
    return load_text(text)


# ---- 色 ----------------------------------------------------------------------

def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lab(c: RGB) -> Tuple[float, float, float]:
    """sRGB（0〜255）→ CIE Lab（D65）。"""
    r, g, b = (_lin(v / 255) for v in c)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: RGB, b: RGB) -> float:
    return math.dist(lab(a), lab(b))


def nearest(c: RGB, kit: Dict) -> Tuple[Dict, float]:
    best = min(kit["colors"], key=lambda k: delta_e(c, hex_rgb(k["hex"])))
    return best, delta_e(c, hex_rgb(best["hex"]))


def judge_color(what: str, c: RGB, kit: Dict) -> Tuple[Optional[str], Optional[str]]:
    """（外れの文 か None, 合ったキットの色の名前 か None）。"""
    k, de = nearest(c, kit)
    if de <= kit["tolerance"]:
        return None, k["name"]
    return (f"{what} {rgb_hex(c)} はキットにない色です（いちばん近いのは「{k['name']}」{k['hex']}、ΔE {de:.1f}。"
            f"許すのは {kit['tolerance']:g} まで）"), None


_TAG = re.compile(r"(<[^<>]*>)")
_ATTR = re.compile(r"""([A-Za-z_]+)\s*=\s*(["'])(.*?)\2""", re.S)     # 属性を前から順に読む（値の中の「color=」は拾わない）
_FG = ("foreground", "fgcolor", "color")
_BG = ("background", "bgcolor")
_LINE = ("underline_color", "strikethrough_color", "overline_color")   # 下線・取り消し線・上線の色（くらべない）
_HEX = re.compile(r"#([0-9A-Fa-f]{3}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}|[0-9A-Fa-f]{9}|[0-9A-Fa-f]{12})")


def parse_hex(value: str) -> Optional[str]:
    """Pango が読む # の書き方を #RRGGBB にする（#RGB・#RGBA・#RRGGBB・#RRGGBBAA・#RRRGGGBBB・#RRRRGGGGBBBB）。
    透明さ（A）は捨てる。読めなければ None（色の名前は、ここでは読まない）。"""
    m = _HEX.fullmatch(value.strip())
    if not m:
        return None
    h = m.group(1)
    if len(h) in (3, 4):
        return "#" + "".join(c * 2 for c in h[:3]).upper()
    if len(h) in (6, 8):
        return "#" + h[:6].upper()
    k = len(h) // 3                                  # 9 けたは 3 けたずつ、12 けたは 4 けたずつ。上の 2 けたを使う
    return "#" + "".join(h[i * k:i * k + 2] for i in range(3)).upper()


def read_markup_colors(markup: Optional[str], resolve: Optional[Callable[[str], Optional[str]]] = None) -> Dict[str, List[str]]:
    """マークアップの中の色の指定を読む。
    colors：一部に指定された文字の色（#RRGGBB）。unread：読めなかった文字の色の書き方。background：背景の色の書き方（くらべない）。
    lines：下線・取り消し線・上線の色の書き方（くらべない。「underline_color=#ff0000」の形）。
    resolve は、書き方を #RRGGBB にする関数（GIMP の中では Pango で色の名前も読む）。ないときは parse_hex。"""
    resolve = resolve or parse_hex
    out: Dict[str, List[str]] = {"colors": [], "unread": [], "background": [], "lines": []}
    for part in _TAG.split(markup or ""):
        if not part.startswith("<"):
            continue
        for m in _ATTR.finditer(part):
            attr, raw = m.group(1).lower(), html.unescape(m.group(3)).strip()
            if attr not in _FG + _BG + _LINE:
                continue
            if attr in _BG:
                key, val = "background", raw
            elif attr in _LINE:
                key, val = "lines", f"{attr}={raw[:40]}"
            else:
                h = resolve(raw)
                key, val = ("colors", h.upper()) if h else ("unread", raw[:40])
            if val not in out[key]:
                out[key].append(val)
    return out


def markup_colors(markup: Optional[str], resolve=None) -> List[str]:
    """マークアップの中で、一部に指定されている文字の色（#RRGGBB）。"""
    return read_markup_colors(markup, resolve)["colors"]


def markup_fonts(markup: Optional[str]) -> List[str]:
    return ptext.markup_fonts(markup or "")


# ---- 書体 --------------------------------------------------------------------

STYLE_WORDS = {"Regular", "Bold", "Italic", "Oblique", "Light", "Medium", "Thin", "Black", "Heavy", "SemiBold",
               "Semi-Bold", "ExtraBold", "Extra-Bold", "ExtraLight", "Extra-Light", "Book", "Condensed", "Semi-Condensed",
               "DemiBold", "Demi-Bold", "UltraBold", "Ultra-Bold", "UltraLight", "Ultra-Light", "Ultra-Condensed",
               "Extra-Condensed", "Expanded", "Semi-Expanded", "Normal"} | {f"W{i}" for i in range(1, 10)}   # 大文字・小文字はそのまま


def font_ok(font: str, kit: Dict) -> bool:
    """キットの書体と同じか、キットの書体の名前のあとに、太さ・斜体の言葉だけが続くか。"""
    for f in kit["fonts"]:
        if font == f:
            return True
        if font.startswith(f + " ") and all(w in STYLE_WORDS for w in font[len(f) + 1:].split()):
            return True
    return False


def judge_font(what: str, font: str, kit: Dict) -> Optional[str]:
    if not kit["fonts"] or font_ok(font, kit):
        return None
    return f"{what}「{safety.clean_text(font)[:60]}」はキットにない書体です（キット：{'・'.join(kit['fonts'])}）"


# ---- ロゴ --------------------------------------------------------------------

def is_logo_name(layer_name: str, kit: Dict) -> bool:
    low = layer_name.lower()
    return any(w.lower() in low for w in kit["logo_words"])


def judge_logo(link_path: Optional[str], kit_folder: str, kit: Dict) -> Optional[str]:
    """ロゴのレイヤーが、キットのフォルダのキットのロゴにつながっているか。リンクレイヤーでなければ link_path は None。"""
    if not kit["logos"]:
        return None
    if link_path is None:
        return "ロゴの名前のレイヤーが、リンクレイヤーではありません（キットのロゴにつないでください）"
    real = os.path.realpath(link_path)
    allowed = {os.path.realpath(os.path.join(kit_folder, n)) for n in kit["logos"]}
    if real not in allowed:
        return f"ロゴのレイヤーが、キットにないファイル「{safety.clean_text(os.path.basename(link_path))[:80]}」につながっています（キット：{'・'.join(kit['logos'])}）"
    return None


def unused(kit: Dict, used_colors: Sequence[str], used_fonts: Sequence[str]) -> List[str]:
    out = []
    left = [c["name"] for c in kit["colors"] if c["name"] not in used_colors]
    if left:
        out.append("この画像で使っていないキットの色：" + "・".join(left))
    lf = [f for f in kit["fonts"] if not any(font_ok(u, {"fonts": [f]}) for u in used_fonts)]
    if lf:
        out.append("この画像で使っていないキットの書体：" + "・".join(lf))
    return out


def palette_name(kit: Dict) -> str:
    return f"GPM ブランド：{kit['name']}"
