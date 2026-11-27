# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""文字とフォントの名前を、安全に扱うための部品（core.text）。標準ライブラリだけで動く。

- 利用者や XCF から来た文字は「信用しない入力」として確かめる
  （制御文字・見えない書式文字・向きを変える文字を断る）
- 置き換えは「書いたとおりの文字」だけ。正規表現は使わない（重い式で止まるのを防ぐ）
- GIMP の文字レイヤーの「マークアップ」（一部だけフォントを変えた文字）は、
  タグの外の文字だけを置き換え、タグの中は font の値だけを見る。XML としては読まない
- はんこ風の画像の、文字の並べ方を決める
"""
from __future__ import annotations

import html
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import strictjson
from .strictjson import RecipeError

MAX_FIND = 200            # 探す文字の長さ
MAX_PAIRS = 50            # 置き換えの組の数
MAX_TEXT = 10000          # 置き換えたあとの、1つのレイヤーの文字数
MAX_FONT_NAME = 100
MAX_RECIPE_BYTES = 64 * 1024
MAX_STAMP_CHARS = 4

# 断る文字の種類（Unicode の一般カテゴリ）
#   Cc 制御文字、Cf 書式文字（向きを変える U+202E や、幅のない U+200B など）、Cs サロゲート、Cn 未割り当て
_BAD_CATEGORIES = {"Cc", "Cf", "Cs", "Cn"}


class TextError(ValueError):
    """文字やフォントの名前が決まりに合わないときのエラー。"""


def bad_char(s: str, allow_newline: bool = False) -> Optional[str]:
    """使えない文字があれば、その説明（例：U+202E）を返す。なければ None。"""
    for ch in s:
        if allow_newline and ch == "\n":
            continue
        if unicodedata.category(ch) in _BAD_CATEGORIES:
            return f"U+{ord(ch):04X}"
    return None


def check_user_text(where: str, s, max_len: int, allow_empty: bool = False,
                    allow_newline: bool = False) -> str:
    if not isinstance(s, str):
        raise TextError(f"{where} は文字で書いてください")
    if not s and not allow_empty:
        raise TextError(f"{where} が空です")
    if len(s) > max_len:
        raise TextError(f"{where} は {max_len} 文字までです（いまは {len(s)} 文字）")
    bad = bad_char(s, allow_newline)
    if bad:
        raise TextError(f"{where} に、見えない文字や制御文字（{bad}）が入っています")
    return s


def check_font_name(where: str, s) -> str:
    """フォントの名前。印刷できる文字だけ、100文字まで。< > & " は使えない。"""
    s = check_user_text(where, s, MAX_FONT_NAME)
    if not s.strip() or s != s.strip():
        raise TextError(f"{where} の前後に空白があります")
    if any(c in s for c in '<>&"'):
        raise TextError(f"{where} に < > & \" は使えません")
    return s


# ---- 置き換えの決まり --------------------------------------------------------

@dataclass(frozen=True)
class ReplaceRule:
    font_map: Dict[str, str]                  # 前のフォント名 → 後のフォント名（"*" はすべて）
    pairs: Tuple[Tuple[str, str], ...]        # (探す文字, 置き換える文字)
    match_case: bool


def make_rule(font_from: str, font_to: str, find: str, replace_with: str,
              match_case: bool = True) -> ReplaceRule:
    """画面の入力（1組ずつ）から決まりを作る。font_from が空なら、すべての文字レイヤー。"""
    font_map: Dict[str, str] = {}
    if font_to:
        to = check_font_name("後のフォント", font_to)
        font_map["*" if not font_from else check_font_name("前のフォント", font_from)] = to
    elif font_from:
        raise TextError("前のフォントを書いたときは、後のフォントも書いてください")
    pairs: Tuple[Tuple[str, str], ...] = ()
    if find:
        pairs = ((check_user_text("探す文字", find, MAX_FIND, allow_newline=True),
                  check_user_text("置き換える文字", replace_with, MAX_FIND,
                                  allow_empty=True, allow_newline=True)),)
    elif replace_with:
        raise TextError("置き換える文字だけが書かれています。探す文字も書いてください")
    if not font_map and not pairs:
        raise TextError("変えるもの（フォントか文字）を、1つ以上書いてください")
    return ReplaceRule(font_map, pairs, bool(match_case))


def validate_recipe(data) -> ReplaceRule:
    """レシピ（JSON）から決まりを作る。

    {"version": 1, "fonts": [{"from": "...", "to": "..."}],
     "replace": [{"find": "...", "with": "..."}], "match_case": true}
    """
    strictjson.keys("レシピ全体", data, ("version",), ("name", "note", "fonts", "replace", "match_case"))
    if data["version"] != 1:
        raise RecipeError("version は 1 にしてください")
    font_map: Dict[str, str] = {}
    for i, f in enumerate(strictjson.array("fonts", data.get("fonts", []), MAX_PAIRS)):
        where = f"fonts[{i}]"
        strictjson.keys(where, f, ("from", "to"))
        src = "*" if f["from"] == "*" else check_font_name(f"{where}.from", f["from"])
        if src in font_map:
            raise RecipeError(f"{where}.from「{src}」が2回あります")
        font_map[src] = check_font_name(f"{where}.to", f["to"])
    if "*" in font_map and len(font_map) > 1:
        raise RecipeError("fonts で \"*\"（すべて）を使うときは、ほかの組は書けません")
    pairs: List[Tuple[str, str]] = []
    seen = set()
    for i, r in enumerate(strictjson.array("replace", data.get("replace", []), MAX_PAIRS)):
        where = f"replace[{i}]"
        strictjson.keys(where, r, ("find", "with"))
        find = check_user_text(f"{where}.find", r["find"], MAX_FIND, allow_newline=True)
        rep = check_user_text(f"{where}.with", r["with"], MAX_FIND, allow_empty=True, allow_newline=True)
        if find in seen:
            raise RecipeError(f"{where}.find「{find}」が2回あります")
        seen.add(find)
        pairs.append((find, rep))
    match_case = strictjson.boolean("match_case", data.get("match_case", True))
    if not font_map and not pairs:
        raise RecipeError("fonts か replace に、1つ以上書いてください")
    for k in ("name", "note"):
        if k in data:
            check_user_text(k, data[k], 200, allow_empty=True)
    return ReplaceRule(font_map, tuple(pairs), match_case)


def load_recipe_text(text: str) -> ReplaceRule:
    try:
        return validate_recipe(strictjson.load_json_text(text, MAX_RECIPE_BYTES))
    except TextError as e:
        raise RecipeError(str(e)) from None


def load_recipe_file(path) -> ReplaceRule:
    return load_recipe_text(strictjson.read_text_file(path, MAX_RECIPE_BYTES))


def target_font(rule: ReplaceRule, current: str) -> Optional[str]:
    """このフォントを何に変えるか。変えないなら None。"""
    if "*" in rule.font_map:
        return rule.font_map["*"]
    return rule.font_map.get(current)


# ---- 置き換え ---------------------------------------------------------------

def _pattern(pairs: Sequence[Tuple[str, str]], match_case: bool):
    # 長いものから試す。どれも re.escape するので、書いたとおりの文字としてだけ探す
    finds = sorted({f for f, _ in pairs}, key=len, reverse=True)
    return re.compile("|".join(re.escape(f) for f in finds), 0 if match_case else re.IGNORECASE)


def replace_plain(text: str, pairs: Sequence[Tuple[str, str]], match_case: bool = True
                  ) -> Tuple[str, int]:
    """いっぺんに置き換える（置き換えた結果を、さらに置き換えない）。(新しい文字, 置き換えた数)"""
    if not pairs:
        return text, 0
    table = {f if match_case else f.casefold(): r for f, r in pairs}
    count = 0

    def sub(m):
        nonlocal count
        count += 1
        key = m.group(0) if match_case else m.group(0).casefold()
        if key in table:
            return table[key]
        for f, r in pairs:                     # 大文字小文字の対応が特別な文字のとき
            if f.casefold() == key or f.lower() == m.group(0).lower():
                return r
        count -= 1
        return m.group(0)

    out = _pattern(pairs, match_case).sub(sub, text)
    if len(out) > MAX_TEXT:
        raise TextError(f"置き換えたあとの文字が長すぎます（{MAX_TEXT} 文字まで）")
    return out, count


_TAG = re.compile(r"(<[^<>]*>)")
_FONT_ATTR = re.compile(r"""(\b(?:font|face|font_family|font_desc)\s*=\s*)(["'])(.*?)\2""")


def _escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _escape_attr(s: str) -> str:
    return _escape(s).replace('"', "&quot;").replace("'", "&apos;")


def _new_font_value(value: str, rule: ReplaceRule) -> Optional[str]:
    """font="Noto Serif CJK JP Bold 20" のような値。名前の部分が合えば、置き換えた値を返す。"""
    m = re.fullmatch(r"(.*?)(\s+\d+(?:\.\d+)?(?:px)?)?", value)
    name, size = m.group(1), m.group(2) or ""
    to = target_font(rule, name)
    return None if to is None else to + size


def markup_fonts(markup: str) -> List[str]:
    """マークアップの中で、一部に指定されているフォントの名前。"""
    out = []
    for part in _TAG.split(markup):
        if part.startswith("<"):
            for m in _FONT_ATTR.finditer(part):
                name = re.sub(r"\s+\d+(?:\.\d+)?(?:px)?$", "", html.unescape(m.group(3)))
                if name not in out:
                    out.append(name)
    return out


def replace_markup(markup: str, rule: ReplaceRule) -> Tuple[str, int, int]:
    """マークアップの、タグの外の文字と、タグの中のフォント名を置き換える。

    戻り値：(新しいマークアップ, 文字を置き換えた数, フォントを置き換えた数)
    タグをまたぐ文字（例：「20<b>25</b>」の 2025）は、見つけられない。
    """
    if not markup.startswith("<markup>") or not markup.endswith("</markup>"):
        raise TextError("マークアップの形が違います")
    parts = _TAG.split(markup)
    text_count = font_count = 0
    out = []
    for part in parts:
        if part.startswith("<"):
            def fix(m):
                nonlocal font_count
                new = _new_font_value(html.unescape(m.group(3)), rule)
                if new is None:
                    return m.group(0)
                font_count += 1
                return f'{m.group(1)}"{_escape_attr(new)}"'
            out.append(_FONT_ATTR.sub(fix, part))
        elif part:
            plain = html.unescape(part)
            new, n = replace_plain(plain, rule.pairs, rule.match_case)
            text_count += n
            out.append(_escape(new) if n else part)
    result = "".join(out)
    if len(result) > MAX_TEXT * 4:
        raise TextError("置き換えたあとのマークアップが長すぎます")
    return result, text_count, font_count


def preview(text: Optional[str], limit: int = 30) -> str:
    """一覧に書くための、短い見本（改行は ⏎ にする）。"""
    if not text:
        return ""
    s = text.replace("\n", "⏎")
    return s if len(s) <= limit else s[:limit] + "…"


def strip_markup(markup: str) -> str:
    return html.unescape("".join(p for p in _TAG.split(markup) if not p.startswith("<")))


# ---- はんこ風の画像 ---------------------------------------------------------

def check_stamp_text(s) -> List[str]:
    """はんこの文字。1〜4文字。1文字ずつ並べるので、くっつく文字（濁点の部品など）は断る。"""
    s = check_user_text("はんこの文字", s, MAX_STAMP_CHARS * 4)
    chars = list(s)
    for ch in chars:
        cat = unicodedata.category(ch)
        if cat.startswith("M"):
            raise TextError(f"はんこの文字に、前の文字にくっつく部品（U+{ord(ch):04X}）があります。"
                            "1文字にまとまった文字で書いてください")
        if cat.startswith("Z"):
            raise TextError("はんこの文字に、空白は使えません")
    if not 1 <= len(chars) <= MAX_STAMP_CHARS:
        raise TextError(f"はんこの文字は 1〜{MAX_STAMP_CHARS} 文字にしてください（いまは {len(chars)} 文字）")
    return chars


def stamp_inner_box(size: int, shape: str, border: int) -> Tuple[int, int, int, int]:
    """文字を置ける四角 (x, y, w, h)。丸なら、円の内側に収まる正方形。"""
    pad = max(2, round(size * 0.04))
    if shape == "circle":
        d = size - 2 * border - 2 * pad
        side = math.floor(d / math.sqrt(2))       # 円に内接する正方形
    elif shape == "square":
        side = size - 2 * border - 2 * pad
    else:
        raise TextError("形は circle か square にしてください")
    off = (size - side) // 2
    return off, off, side, side


def stamp_cells(n: int, box: Tuple[int, int, int, int]) -> List[Tuple[int, int, int, int]]:
    """読む順に並べた、1文字ずつの四角。縦書きで、右の列から読む。

    1文字：全体／2・3文字：縦に1列／4文字：2列×2段（右上→右下→左上→左下）
    """
    x, y, w, h = box
    if n == 1:
        return [box]
    if n in (2, 3):
        ch = h // n
        return [(x, y + i * ch, w, ch) for i in range(n)]
    if n == 4:
        cw, ch = w // 2, h // 2
        return [(x + cw, y, cw, ch), (x + cw, y + ch, cw, ch), (x, y, cw, ch), (x, y + ch, cw, ch)]
    raise TextError(f"はんこの文字は 1〜{MAX_STAMP_CHARS} 文字にしてください")


_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


def check_color(s) -> str:
    if not isinstance(s, str) or not _COLOR.fullmatch(s):
        raise TextError("色は #RRGGBB の形（例：#C53D43）で書いてください")
    return s
