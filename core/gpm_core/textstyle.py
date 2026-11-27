# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""文字のスタイル（core.textstyle）。ステップ3-20 段落スタイル・文字スタイル。

- フォント・大きさ・色・字間・行間・字下げ・そろえ方の組み合わせを「スタイル」として JSON に書き、
  読み直して、たくさんの文字レイヤーに 1 回でかけられるようにする
- 大きさは画素（px）だけで持つ。pt で持つと、画像の解像度で大きさが変わる
  （300dpi の画像では、12pt は 50px。GIMP のテストで、12px のときの 4 倍ほどの幅になった）
- 書いてある項目だけをかける（色だけのスタイルなら、色だけ変わる）
- 一部だけ書式を変えた文字レイヤー（マークアップ）は、変えずに飛ばす。
  GIMP 3.2.8 では、フォントをかけても、一部だけ変えたところは元のままだった（テストで確かめた）
- この部品は GIMP なしで動く。値を確かめて、何をかけるかを決めるだけ
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Mapping

from . import safety, strictjson, text
from .strictjson import RecipeError

FORMAT = "gpm-textstyle"
VERSION = 1
MAX_BYTES = 16 * 1024
MAX_NAME = 60
MAX_LAYERS = 500                      # 1 回でかける文字レイヤーの数
JUSTIFY = ("left", "right", "center", "fill")
JUSTIFY_LABELS = {"left": "左そろえ", "right": "右そろえ", "center": "中央そろえ", "fill": "両端そろえ"}
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
# 項目：(いちばん小さい値, いちばん大きい値, 表示の名前)
NUMBERS = {"size_px": (1, 2000, "大きさ"), "letter_spacing": (-100, 500, "字間"),
           "line_spacing": (-200, 1000, "行間"), "indent": (-500, 500, "字下げ")}
FIELDS = ("font",) + tuple(NUMBERS) + ("color", "justify")
CHAR_FIELDS = ("font", "size_px", "color", "letter_spacing")        # 文字のスタイルにあたる項目
PARA_FIELDS = ("line_spacing", "indent", "justify")                 # 段落のスタイルにあたる項目

BUILTIN: Dict[str, Dict[str, Any]] = {
    "heading": {"format": FORMAT, "version": VERSION, "name": "見出し",
                "font": "Sans-serif Bold", "size_px": 48, "color": "#222222", "justify": "center"},
    "body": {"format": FORMAT, "version": VERSION, "name": "本文",
             "font": "Sans-serif", "size_px": 16, "color": "#333333", "line_spacing": 4, "justify": "left"},
}


class StyleError(ValueError):
    """スタイルが決まりに合わないときのエラー。"""


def _number(key: str, v: Any) -> float:
    lo, hi, label = NUMBERS[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise StyleError(f"{label}（{key}）は数で書いてください")
    if not math.isfinite(v) or not lo <= v <= hi:
        raise StyleError(f"{label}（{key}）は {lo}〜{hi} にしてください（いま {v}）")
    return float(v)


def check(data: Any) -> Dict[str, Any]:
    """スタイルの値を全部確かめて、決まった形にして返す。"""
    try:
        d = strictjson.keys("スタイル", data, ("format", "version", "name"), FIELDS)
    except RecipeError as e:
        raise StyleError(str(e)) from None
    if d["format"] != FORMAT or d["version"] != VERSION:
        raise StyleError(f"このスタイルの形には対応していません（format は {FORMAT}、version は {VERSION}）")
    try:
        name = text.check_user_text("スタイルの名前", d["name"], MAX_NAME)
    except text.TextError as e:
        raise StyleError(str(e)) from None
    if safety.looks_empty(name):
        raise StyleError("スタイルの名前が空です")
    out: Dict[str, Any] = {"format": FORMAT, "version": VERSION, "name": name}
    if "font" in d:
        try:
            out["font"] = text.check_font_name("フォントの名前", d["font"])
        except text.TextError as e:
            raise StyleError(str(e)) from None
    for key in NUMBERS:
        if key in d:
            out[key] = _number(key, d[key])
    if "color" in d:
        if not isinstance(d["color"], str) or not COLOR_RE.fullmatch(d["color"]):
            raise StyleError("色（color）は #1f4e8c のように書いてください")
        out["color"] = d["color"].lower()
    if "justify" in d:
        if d["justify"] not in JUSTIFY:
            raise StyleError(f"そろえ方（justify）は {'・'.join(JUSTIFY)} のどれかにしてください")
        out["justify"] = d["justify"]
    if not any(k in out for k in FIELDS):
        raise StyleError("かける項目が 1 つもありません（font・size_px・color など）")
    return out


def load_text(s: str) -> Dict[str, Any]:
    try:
        data = strictjson.load_json_text(s, MAX_BYTES)
    except RecipeError as e:
        raise StyleError(str(e).replace("レシピ", "スタイルのファイル")) from None
    except RecursionError:
        raise StyleError("入れ子が深すぎます") from None
    except ValueError:                                   # 4300 桁を超える整数など
        raise StyleError("数が長すぎます") from None
    return check(data)


def load_file(path) -> Dict[str, Any]:
    try:
        s = strictjson.read_text_file(path, MAX_BYTES)   # リンク・パイプなどは読まない
    except RecipeError as e:
        raise StyleError(str(e).replace("レシピ", "スタイル")) from None
    except UnicodeDecodeError:
        raise StyleError("スタイルのファイルは UTF-8 で書いてください") from None
    return load_text(s)


def dump(style: Mapping[str, Any]) -> str:
    d = check(dict(style))
    for key in NUMBERS:
        if key in d and d[key] == int(d[key]):
            d[key] = int(d[key])
    return json.dumps(d, ensure_ascii=False, indent=2) + "\n"


def file_name(name: str) -> str:
    return safety.safe_filename(name, "style")[:40] + ".gpm-textstyle.json"


def to_px(value: float, unit_factor: float, resolution: float) -> float:
    """GIMP の大きさ（値・単位の 1 インチあたりの数・画像の解像度）を画素にする。画素の単位は factor 0。"""
    if unit_factor <= 0:
        return float(value)
    return float(value) * resolution / unit_factor


def describe(style: Mapping[str, Any]) -> List[str]:
    parts = []
    if "font" in style:
        parts.append(f"フォント {style['font']}")
    if "size_px" in style:
        parts.append(f"大きさ {style['size_px']:g}px")
    if "color" in style:
        parts.append(f"色 {style['color']}")
    for key in ("letter_spacing", "line_spacing", "indent"):
        if key in style:
            parts.append(f"{NUMBERS[key][2]} {style[key]:g}")
    if "justify" in style:
        parts.append(JUSTIFY_LABELS[style["justify"]])
    return [f"スタイル「{style['name']}」：" + "・".join(parts)]
