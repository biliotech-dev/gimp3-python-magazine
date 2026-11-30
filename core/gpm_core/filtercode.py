# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-28：フィルター（GEGL の操作）を選ぶと、Gimp.DrawableFilter の Python のコードを出す（GIMP なしで動く部分）。

- フィルターの名前は、GIMP が使えると返した名前の一覧にあるものだけ。ないときは、近い名前を勧める
- 設定は「名前=値」を自分で読む（eval しない）。名前はそのフィルターの設定にあるものだけ。値は設定の型
  （小数・整数・はい/いいえ・選択肢・色）に合わせて変換し、範囲と選択肢を確かめる
  （GIMP 3.2.8 は、範囲の外の数や知らない選択肢を、例外にせず前の値のまま残した。出るのは警告の文だけ）
- コードに入れる値は repr() で書く。作ったコードは ast で読み直し、決まった形の行だけでできているかを確かめる
- 作ったコードは、このツールの中では動かさない（exec しない）。試しに使うときは、同じ設定をツールが自分でかける
"""
from __future__ import annotations

import ast
import difflib
import math
import re
from typing import Dict, List, Optional, Sequence, Tuple

NAME_RE = re.compile(r"[a-z][a-z0-9]*:[a-z0-9][a-z0-9-]*")
KEY_RE = re.compile(r"[a-z][a-z0-9-]*")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?")
MAX_SETTINGS_TEXT = 2000
MAX_SETTINGS = 30
MAX_VALUE = 100
TYPES = ("double", "int", "uint", "boolean", "choice", "color")
TRUE_WORDS = {"true", "yes", "on", "1", "はい"}
FALSE_WORDS = {"false", "no", "off", "0", "いいえ"}
MODES = {"merge": "merge_filter", "append": "append_filter"}
MODE_NAMES = {"merge": "レイヤーに焼きこむ（merge_filter）", "append": "あとから直せる形で足す（append_filter）"}


class FilterCodeError(ValueError):
    pass


def check_name(name: str, available: Sequence[str]) -> str:
    s = (name or "").strip()
    if not NAME_RE.fullmatch(s) or s not in available:
        near = difflib.get_close_matches(s, list(available), n=3, cutoff=0.6)
        tip = f"（近い名前：{'・'.join(near)}）" if near else ""
        raise FilterCodeError(f"「{s[:60]}」というフィルターは、この GIMP にありません{tip}")
    return s


def parse_settings(text: str) -> List[Tuple[str, str]]:
    """「名前=値」を「,」か改行で区切って読む。計算や eval はしない。"""
    t = text or ""
    if len(t) > MAX_SETTINGS_TEXT:
        raise FilterCodeError(f"設定の文字が長すぎます（上限 {MAX_SETTINGS_TEXT} 文字）")
    out: List[Tuple[str, str]] = []
    for part in re.split(r"[,\n]", t):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise FilterCodeError(f"「名前=値」の形になっていません：{part[:40]}")
        k, v = (x.strip() for x in part.split("=", 1))
        if not KEY_RE.fullmatch(k):
            raise FilterCodeError(f"設定の名前は、小文字・数字・「-」だけです：{k[:40]}")
        if len(v) > MAX_VALUE:
            raise FilterCodeError(f"値が長すぎます（上限 {MAX_VALUE} 文字）：{k}")
        if any(k == x for x, _ in out):
            raise FilterCodeError(f"同じ設定が 2 回あります：{k}")
        out.append((k, v))
    if len(out) > MAX_SETTINGS:
        raise FilterCodeError(f"設定が多すぎます（上限 {MAX_SETTINGS} 個）")
    return out


def convert(desc: Dict, raw: str):
    """設定の型に合わせて、文字を値にする。範囲・選択肢も確かめる。"""
    t, name = desc["type"], desc["name"]
    if t == "double":
        try:
            v = float(raw)
        except ValueError:
            raise FilterCodeError(f"{name} は数です：{raw}") from None
        if not math.isfinite(v):
            raise FilterCodeError(f"{name} に使えない数です：{raw}")
    elif t in ("int", "uint"):
        if not re.fullmatch(r"[+-]?\d{1,12}", raw):
            raise FilterCodeError(f"{name} は整数です：{raw}")
        v = int(raw)
    elif t == "boolean":
        w = raw.strip().lower()
        if w in TRUE_WORDS:
            return True
        if w in FALSE_WORDS:
            return False
        raise FilterCodeError(f"{name} は true か false です：{raw}")
    elif t == "choice":
        if raw not in desc.get("choices", ()):
            raise FilterCodeError(f"{name} の選択肢は {'・'.join(desc.get('choices', ()))} です：{raw}")
        return raw
    elif t == "color":
        if not COLOR_RE.fullmatch(raw):
            raise FilterCodeError(f"{name} は #RRGGBB の形の色です：{raw}")
        return raw.upper()
    else:
        raise FilterCodeError(f"{name} は、このツールでは扱わない型です（{desc.get('gtype', t)}）")
    lo, hi = desc.get("min"), desc.get("max")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise FilterCodeError(f"{name} は {fmt_num(lo)}〜{fmt_num(hi)} です：{raw}")
    return v


def fmt_num(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def build_values(descs: Sequence[Dict], settings: Sequence[Tuple[str, str]]) -> List[Tuple[str, str, object]]:
    """[(名前, 型, 値)]。名前はそのフィルターの設定にあるものだけ。"""
    by = {d["name"]: d for d in descs}
    out = []
    for k, raw in settings:
        if k not in by:
            near = difflib.get_close_matches(k, list(by), n=3, cutoff=0.6)
            tip = f"（近い名前：{'・'.join(near)}）" if near else ""
            raise FilterCodeError(f"このフィルターに「{k}」という設定はありません{tip}")
        out.append((k, by[k]["type"], convert(by[k], raw)))
    return out


def values_naive(settings: Sequence[Tuple[str, str]]) -> List[Tuple[str, str, object]]:
    """失敗の見本：値を文字のまま渡す（使わない）。"""
    return [(k, "text", v) for k, v in settings]


def literal(t: str, v) -> str:
    if t == "color":
        return f"Gegl.Color.new({v!r})"
    return repr(v)


def render(name: str, title: str, values: Sequence[Tuple[str, str, object]], mode: str = "merge") -> str:
    if mode not in MODES:
        raise FilterCodeError("かけかたは merge か append です")
    imports = "from gi.repository import Gegl, Gimp" if any(t == "color" for _, t, _ in values) else \
        "from gi.repository import Gimp"
    lines = [f"# GPM で作ったコード：{safe_comment(title)}（{name}）",
             "# drawable は、フィルターをかけるレイヤー（Gimp.Drawable）です",
             imports,
             f"drawable_filter = Gimp.DrawableFilter.new(drawable, {name!r}, {title!r})",
             "config = drawable_filter.get_config()"]
    lines += [f"config.set_property({k!r}, {literal(t, v)})" for k, t, v in values]
    lines += ["drawable_filter.update()", f"drawable.{MODES[mode]}(drawable_filter)"]
    return "\n".join(lines) + "\n"


def safe_comment(s: str) -> str:
    """コメントに入れる文字：改行や制御文字を消し、短くする。"""
    return re.sub(r"[\x00-\x1f\x7f\u2028\u2029\u202a-\u202e\u2066-\u2069]", " ", s or "")[:60]


def render_naive(name: str, settings: Sequence[Tuple[str, str]], mode: str = "merge") -> str:
    """失敗の見本：入れた文字を、そのままコードに埋めこむ（使わない）。"""
    lines = ["from gi.repository import Gimp",
             f'drawable_filter = Gimp.DrawableFilter.new(drawable, "{name}", "filter")',
             "config = drawable_filter.get_config()"]
    lines += [f'config.set_property("{k}", {v})' for k, v in settings]
    lines += ["drawable_filter.update()", f"drawable.{MODES[mode]}(drawable_filter)"]
    return "\n".join(lines) + "\n"


def _is_str(node) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _num_ok(node) -> bool:
    """数の定数は、有限の int か float だけ（True・False・1e400 は数として扱わない）。"""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node = node.operand
    return (isinstance(node, ast.Constant) and type(node.value) in (int, float)
            and math.isfinite(node.value))


def _str_ok(node, src: str) -> bool:
    """文字の定数は、1 つの引用符でそのまま書いた形だけ（'#33' '6699' のような、つなげた文字や \\x の書き方は断る）。"""
    if not _is_str(node):
        return False
    seg, v = ast.get_source_segment(src, node), node.value
    return seg == repr(v) or (seg == f'"{v}"' and '"' not in v and "\\" not in v)


def _value_ok(node, src: str) -> bool:
    if isinstance(node, ast.Constant) and type(node.value) is bool:
        return True
    if _num_ok(node):
        return True
    if isinstance(node, ast.Constant):
        return _str_ok(node, src)
    return (isinstance(node, ast.Call) and ast.unparse(node.func) == "Gegl.Color.new" and len(node.args) == 1
            and not node.keywords and _str_ok(node.args[0], src) and bool(COLOR_RE.fullmatch(node.args[0].value)))


def _kind_ok(t: str, node) -> bool:
    """設定の型と、コードに書いた値の形が合うか（数のところに True を書いたら断る）。"""
    if t in ("double", "int", "uint"):
        return _num_ok(node)
    if t == "boolean":
        return isinstance(node, ast.Constant) and type(node.value) is bool
    if t == "choice":
        return _is_str(node)
    if t == "color":
        return isinstance(node, ast.Call)
    return False


def verify(src: str, name: str, values: Sequence[Tuple[str, str, object]]) -> List[str]:
    """作ったコードが、決まった形の行だけでできているか、入れた名前と値のとおりかを確かめる。

    name と values（build_values の結果）は省けない。形だけを見ると、手で書きかえた
    1e400 や True や、つなげた文字が通ってしまうことがあるため。問題の一覧を返す（空なら問題なし）。
    """
    if not isinstance(name, str) or values is None:
        raise TypeError("verify には、フィルターの名前と入れた値が要ります")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"Python として読めません（{e.msg}、{e.lineno} 行目）"]
    problems: List[str] = []
    seen = []
    for node in tree.body:
        line = getattr(node, "lineno", 0)
        u = ast.unparse(node)
        if isinstance(node, ast.ImportFrom) and node.module == "gi.repository" and \
                all(a.name in ("Gimp", "Gegl") and a.asname is None for a in node.names):
            continue
        if u == "config = drawable_filter.get_config()" or u == "drawable_filter.update()" or \
                u in ("drawable.merge_filter(drawable_filter)", "drawable.append_filter(drawable_filter)"):
            continue
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "drawable_filter" and len(node.targets) == 1:
            c = node.value
            if isinstance(c, ast.Call) and ast.unparse(c.func) == "Gimp.DrawableFilter.new" and len(c.args) == 3 \
                    and ast.unparse(c.args[0]) == "drawable" and _str_ok(c.args[1], src) and _str_ok(c.args[2], src) \
                    and not c.keywords:
                if c.args[1].value != name:
                    problems.append(f"フィルターの名前が、選んだものと違います（{line} 行目）")
                continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            c = node.value
            if ast.unparse(c.func) == "config.set_property" and len(c.args) == 2 and not c.keywords \
                    and _str_ok(c.args[0], src) and _value_ok(c.args[1], src):
                seen.append((c.args[0].value, c.args[1]))
                continue
        problems.append(f"決まった形でない行があります（{line} 行目）：{u[:60]}")
    if not problems:
        want = [(k, literal(t, v)) for k, t, v in values]
        got = [(k, ast.unparse(n)) for k, n in seen]
        kinds = all(_kind_ok(t, n) for (_, t, _), (_, n) in zip(values, seen))
        if got != want or not kinds:
            problems.append("設定の値が、入れたものと違います")
    return problems


def describe_prop(desc: Dict) -> str:
    t = desc["type"]
    extra = ""
    if t in ("double", "int", "uint"):
        extra = f" {fmt_num(desc.get('min'))}〜{fmt_num(desc.get('max'))}"
    elif t == "choice":
        extra = " " + "・".join(desc.get("choices", ()))
    d = desc.get("default")
    return f"{desc['name']}（{desc.get('gtype', t)}{extra}、最初は {fmt_num(d) if d is not None else '—'}）"


def code_name(name: str) -> str:
    return name.split(":", 1)[1] + "-filter.py"
