# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""手順書（レシピ）を JSON で読み、決まりに合うかを厳しく調べる（core.recipe）。

- 読むのは JSON だけ。eval・pickle・YAML の load は使わない（T07）。
- 知らない項目・範囲外の値は、黙って無視せずにエラーにする。
- ファイルの大きさにも上限をつける。
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

MAX_RECIPE_BYTES = 64 * 1024
MAX_RULES = 50
MAX_SIDE = 30_000

FORMATS = ("jpeg", "png", "webp")
SOURCE_FORMATS = ("png", "jpeg", "gif", "webp", "bmp", "tiff")
ORIENTATIONS = ("portrait", "landscape", "square")
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_SUFFIX = re.compile(r"[0-9A-Za-z_\-]{0,30}")


class RecipeError(ValueError):
    """レシピが決まりに合わないときのエラー。どこが違うかを日本語で伝える。"""


def _int(where: str, v: Any, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise RecipeError(f"{where} は整数で書いてください")
    if not lo <= v <= hi:
        raise RecipeError(f"{where} は {lo}〜{hi} の範囲にしてください（いまは {v}）")
    return v


def _bool(where: str, v: Any) -> bool:
    if not isinstance(v, bool):
        raise RecipeError(f"{where} は true か false で書いてください")
    return v


def _choice(where: str, v: Any, options) -> str:
    if v not in options:
        raise RecipeError(f"{where} は {', '.join(options)} のどれかにしてください")
    return v


def _color(where: str, v: Any) -> str:
    if not isinstance(v, str) or not _COLOR.fullmatch(v):
        raise RecipeError(f"{where} は #RRGGBB の形で書いてください")
    return v.upper()


def _suffix(where: str, v: Any) -> str:
    if not isinstance(v, str) or not _SUFFIX.fullmatch(v):
        raise RecipeError(f"{where} は英数字・_・- の30文字以内にしてください")
    return v


def _formats(where: str, v: Any) -> List[str]:
    if not isinstance(v, list) or not 0 < len(v) <= len(SOURCE_FORMATS):
        raise RecipeError(f"{where} は形式の名前のリストにしてください")
    return [_choice(f"{where}[{i}]", x, SOURCE_FORMATS) for i, x in enumerate(v)]


# 「すること」の項目と、その調べ方
_ACTION_RULES = {
    "long_edge": lambda w, v: _int(w, v, 0, MAX_SIDE),
    "max_width": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "max_height": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "allow_upscale": _bool,
    "pad": _bool,
    "background": _color,
    "format": lambda w, v: _choice(w, v, FORMATS),
    "quality": lambda w, v: _int(w, v, 1, 100),
    "suffix": _suffix,
    "skip": _bool,
}

# 「条件」の項目と、その調べ方
_CONDITION_RULES = {
    "orientation": lambda w, v: _choice(w, v, ORIENTATIONS),
    "min_width": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "max_width": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "min_height": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "max_height": lambda w, v: _int(w, v, 1, MAX_SIDE),
    "formats": _formats,
}

DEFAULT_ACTION = {"long_edge": 0, "allow_upscale": False, "pad": False,
                  "background": "#FFFFFF", "format": "jpeg", "quality": 85,
                  "suffix": "", "skip": False}


def _check_dict(where: str, d: Any, rules: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(d, dict):
        raise RecipeError(f"{where} は {{ }} の形で書いてください")
    out = {}
    for key, value in d.items():
        if key not in rules:
            raise RecipeError(f"{where} に知らない項目「{key}」があります。"
                              f"使える項目：{', '.join(rules)}")
        out[key] = rules[key](f"{where}.{key}", value)
    return out


def _check_action(where: str, d: Any) -> Dict[str, Any]:
    action = _check_dict(where, d, _ACTION_RULES)
    if action.get("pad") and not ("max_width" in action and "max_height" in action):
        raise RecipeError(f"{where}：pad を使うときは max_width と max_height も書いてください")
    return action


def validate_recipe(data: Any) -> Dict[str, Any]:
    """読みこんだ JSON を調べて、整えた形で返す。"""
    if not isinstance(data, dict):
        raise RecipeError("レシピ全体は { } の形で書いてください")
    allowed = {"version", "name", "rules", "default"}
    for key in data:
        if key not in allowed:
            raise RecipeError(f"知らない項目「{key}」があります。使える項目：{', '.join(sorted(allowed))}")
    if data.get("version") != 1:
        raise RecipeError("version は 1 にしてください")
    name = data.get("name", "")
    if not isinstance(name, str) or len(name) > 60:
        raise RecipeError("name は60文字以内の文字にしてください")
    rules_in = data.get("rules", [])
    if not isinstance(rules_in, list) or len(rules_in) > MAX_RULES:
        raise RecipeError(f"rules は {MAX_RULES} 個以内のリストにしてください")
    rules = []
    for i, r in enumerate(rules_in):
        where = f"rules[{i}]"
        if not isinstance(r, dict) or set(r) - {"name", "when", "do"} or "do" not in r:
            raise RecipeError(f"{where} は name・when・do の3つで書いてください（do は必須）")
        rname = r.get("name", f"ルール{i + 1}")
        if not isinstance(rname, str) or len(rname) > 40:
            raise RecipeError(f"{where}.name は40文字以内にしてください")
        rules.append({"name": rname,
                      "when": _check_dict(f"{where}.when", r.get("when", {}), _CONDITION_RULES),
                      "do": _check_action(f"{where}.do", r["do"])})
    default = dict(DEFAULT_ACTION)
    default.update(_check_action("default", data.get("default", {})))
    return {"version": 1, "name": name, "rules": rules, "default": default}


def _reject_constant(name):
    raise RecipeError(f"{name} は使えません")


def load_recipe_text(text: str) -> Dict[str, Any]:
    if len(text.encode("utf-8")) > MAX_RECIPE_BYTES:
        raise RecipeError(f"レシピが大きすぎます（上限 {MAX_RECIPE_BYTES // 1024}KB）")
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as e:
        raise RecipeError(f"JSON の書き方が違います（{e.lineno}行目 {e.colno}文字目）") from None
    return validate_recipe(data)


def load_recipe_file(path) -> Dict[str, Any]:
    p = Path(path)
    if p.stat().st_size > MAX_RECIPE_BYTES:
        raise RecipeError(f"レシピが大きすぎます（上限 {MAX_RECIPE_BYTES // 1024}KB）")
    return load_recipe_text(p.read_text(encoding="utf-8"))


def matches(when: Dict[str, Any], fmt: str, width: int, height: int) -> bool:
    from .layout import orientation
    if "orientation" in when and orientation(width, height) != when["orientation"]:
        return False
    if "formats" in when and fmt not in when["formats"]:
        return False
    if width < when.get("min_width", 0) or height < when.get("min_height", 0):
        return False
    if width > when.get("max_width", math.inf) or height > when.get("max_height", math.inf):
        return False
    return True


def choose_action(recipe: Dict[str, Any], fmt: str, width: int,
                  height: int) -> Tuple[str, Dict[str, Any]]:
    """上から順に条件を調べ、最初に合ったルールの「すること」を返す。

    合うものがなければ default を使う。戻り値は（ルールの名前, すること）。
    ルールの「すること」に書いていない項目は default の値を使う（ただし skip は除く）。
    """
    for rule in recipe["rules"]:
        if matches(rule["when"], fmt, width, height):
            action = dict(recipe["default"])
            action["skip"] = False          # default の skip は、ルールに合ったものには使わない
            action.update(rule["do"])
            return rule["name"], action
    return "default", dict(recipe["default"])
