# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""アクション（フィルターの手順）を JSON に記録し、読み直して再生の計画を立てる（core.recipe）。

GIMP 3.2 には、操作をそのまま録画する仕組み（マクロ）がない。この部品は、レイヤーに
「あとから直せる形」で残っているフィルター（DrawableFilter）を、上から下まで読み、
名前と設定の値を JSON にする。再生するときは、全部の手順を先に確かめてから、1 つずつかける。

- 読むのは JSON だけ。eval・pickle は使わない（T07）。NaN・Infinity も断る。
- ファイルの大きさ（64KB）・手順の数（30）・文字の長さに上限をつける（T03）。
- フィルターの名前は、再生する GIMP が「使える」と返したものだけ。設定の名前・型・範囲・選択肢も、
  その GIMP に聞いて確かめる（知らない設定や範囲の外は、GIMP が黙って前の値のまま残すため）。
- GIMP なしで動く。GIMP から読んだ値は、呼ぶ側が Python の値（数・真偽・文字・#RRGGBBAA）にして渡す。
"""
from __future__ import annotations

import difflib
import json
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

FORMAT = "gpm-action"
VERSION = 1
MAX_BYTES = 64 * 1024
MAX_STEPS = 30
MAX_VALUES = 40
MAX_TEXT = 60
NAME_RE = re.compile(r"[a-z][a-z0-9]*:[a-z0-9][a-z0-9-]*")
KEY_RE = re.compile(r"[a-z][a-z0-9-]{0,39}")
COLOR_RE = re.compile(r"#[0-9A-F]{8}")
BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}
RECORDABLE = ("double", "int", "uint", "boolean", "choice", "color")


class ActionError(ValueError):
    """アクションが決まりに合わないときのエラー。どこが違うかを日本語で伝える。"""


# ---- 色（GEGL の中の値は、光の量にそろえた直線の値。ファイルには sRGB の #RRGGBBAA で書く）

def _to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def color_hex(rgba_linear: Sequence[float]) -> str:
    r, g, b, a = rgba_linear
    vals = [_to_srgb(r), _to_srgb(g), _to_srgb(b), min(max(a, 0.0), 1.0)]
    return "#" + "".join(f"{round(v * 255):02X}" for v in vals)


# ---- 記録

def encode_value(desc: Mapping[str, Any], value: Any):
    """GIMP から読んだ 1 つの値を、JSON に書ける形にする。書けない型は None（記録しない）。"""
    t = desc["type"]
    if t == "double":
        return round(float(value), 6) if math.isfinite(float(value)) else None
    if t in ("int", "uint"):
        return int(value)
    if t == "boolean":
        return bool(value)
    if t == "choice":
        return str(value)
    if t == "color":
        return color_hex(value)
    return None


def record_step(op: str, title: str, opacity: float, descs: Sequence[Mapping[str, Any]],
                read: Mapping[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """1 つのフィルターを手順にする。（手順, 記録しなかった設定の名前）を返す。

    read は、設定の名前 → GIMP から読んだ値（色は直線の (r, g, b, a)）。
    最初の値と同じ設定も書く（再生する GIMP の最初の値が違っても、同じ結果になるように）。
    """
    values, skipped = {}, []
    for d in descs:
        if d["name"] not in read:
            continue
        v = encode_value(d, read[d["name"]]) if d["type"] in RECORDABLE else None
        if v is None:
            skipped.append(d["name"])
        else:
            values[d["name"]] = v
    step = {"op": op, "title": clean_text(title, "フィルターの名前") or op,
            "opacity": round(min(max(float(opacity), 0.0), 1.0), 4), "values": values}
    return step, skipped


def play_order(top_first: Sequence[Any]) -> List[Any]:
    """GIMP の get_filters() は、上（あとからかけたもの）から順に返す。再生はかけた順（下から）。"""
    return list(reversed(list(top_first)))


def make_action(name: str, steps: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not steps:
        raise ActionError("記録するフィルターがありません。レイヤーに「あとから直せる形」でかけたフィルターを残してください")
    if len(steps) > MAX_STEPS:
        raise ActionError(f"手順が多すぎます（上限 {MAX_STEPS}）")
    return {"format": FORMAT, "version": VERSION, "name": clean_text(name, "アクションの名前") or "action",
            "steps": list(steps)}


def dump(action: Mapping[str, Any]) -> str:
    text = json.dumps(action, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ActionError(f"アクションが大きすぎます（上限 {MAX_BYTES // 1024}KB）")
    return text


def dump_naive(raw: Mapping[str, Any]) -> str:
    """失敗の見本：GIMP から読んだ値を、そのまま JSON にする（使わない）。"""
    return json.dumps(raw)


def file_name(name: str) -> str:
    stem = re.sub(r"[^0-9A-Za-z_-]+", "-", name).strip("-")[:40] or "action"
    return f"{stem}.gpm-action.json"


# ---- 読み直し

def clean_text(raw: Any, what: str) -> str:
    if not isinstance(raw, str):
        raise ActionError(f"{what} は文字で書いてください")
    if len(raw) > MAX_TEXT:
        raise ActionError(f"{what} が長すぎます（上限 {MAX_TEXT} 文字）")
    if any(ord(c) < 32 or ord(c) == 127 or ord(c) in BIDI for c in raw):
        raise ActionError(f"{what} に、改行や見えない制御の文字は使えません")
    return raw.strip()


def _reject_constant(name):
    raise ActionError(f"{name} は使えません（ふつうの数で書いてください）")


def _no_dup_keys(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ActionError(f"同じ項目「{k}」が 2 回あります")
        d[k] = v
    return d


def load_text(text: str) -> Dict[str, Any]:
    """JSON を読んで、形を確かめる（フィルターの中身は plan で、再生する GIMP に聞いて確かめる）。"""
    if not isinstance(text, str):
        raise ActionError("アクションは文字（JSON）で渡してください")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ActionError(f"アクションが大きすぎます（上限 {MAX_BYTES // 1024}KB）")
    try:
        data = json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_dup_keys)
    except json.JSONDecodeError as e:
        raise ActionError(f"JSON の書き方が違います（{e.lineno} 行目 {e.colno} 文字目）") from None
    except RecursionError:
        raise ActionError("入れ子が深すぎます") from None
    return check_shape(data)


def check_shape(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ActionError("アクション全体は { } の形で書いてください")
    extra = set(data) - {"format", "version", "name", "steps"}
    if extra:
        raise ActionError(f"知らない項目があります：{'・'.join(sorted(extra))}")
    if data.get("format") != FORMAT or data.get("version") != VERSION:
        raise ActionError(f"format は {FORMAT}、version は {VERSION} のファイルだけ読めます")
    name = clean_text(data.get("name", ""), "アクションの名前")
    steps = data.get("steps")
    if not isinstance(steps, list) or not 0 < len(steps) <= MAX_STEPS:
        raise ActionError(f"steps は 1〜{MAX_STEPS} 個のリストにしてください")
    out = []
    for i, s in enumerate(steps, 1):
        where = f"{i} 番目の手順"
        if not isinstance(s, dict) or set(s) - {"op", "title", "opacity", "values"} or "op" not in s:
            raise ActionError(f"{where} は op・title・opacity・values で書いてください（op は必須）")
        op = s["op"]
        if not isinstance(op, str) or not NAME_RE.fullmatch(op):
            raise ActionError(f"{where}：フィルターの名前の形が違います")
        title = clean_text(s.get("title", op), f"{where}の title") or op
        opacity = s.get("opacity", 1.0)
        if isinstance(opacity, bool) or not isinstance(opacity, (int, float)) or not 0 <= opacity <= 1:
            raise ActionError(f"{where}：opacity は 0〜1 の数にしてください")
        values = s.get("values", {})
        if not isinstance(values, dict) or len(values) > MAX_VALUES:
            raise ActionError(f"{where}：values は {MAX_VALUES} 個までの {{ }} にしてください")
        for k, v in values.items():
            if not KEY_RE.fullmatch(k):
                raise ActionError(f"{where}：設定の名前の形が違います（{k[:40]}）")
            if not (isinstance(v, (bool, int, float, str))):
                raise ActionError(f"{where}：{k} の値は、数・true/false・文字のどれかにしてください")
            if isinstance(v, str) and len(v) > MAX_TEXT:
                raise ActionError(f"{where}：{k} の値が長すぎます")
        out.append({"op": op, "title": title, "opacity": float(opacity), "values": dict(values)})
    return {"format": FORMAT, "version": VERSION, "name": name, "steps": out}


def check_value(where: str, desc: Mapping[str, Any], v: Any):
    t, k = desc["type"], desc["name"]
    if t in ("double", "int", "uint"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ActionError(f"{where}：{k} は数で書いてください")
        if t != "double" and not (isinstance(v, int) or float(v).is_integer()):
            raise ActionError(f"{where}：{k} は整数で書いてください")
        v = float(v) if t == "double" else int(v)
        lo, hi = desc.get("min"), desc.get("max")
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            raise ActionError(f"{where}：{k} は {_num(lo)}〜{_num(hi)} の範囲です（いまは {_num(v)}）")
        return v
    if t == "boolean":
        if not isinstance(v, bool):
            raise ActionError(f"{where}：{k} は true か false で書いてください")
        return v
    if t == "choice":
        if v not in desc.get("choices", ()):
            raise ActionError(f"{where}：{k} の選択肢は {'・'.join(desc.get('choices', ()))} です")
        return v
    if t == "color":
        if not isinstance(v, str) or not COLOR_RE.fullmatch(v.upper()):
            raise ActionError(f"{where}：{k} は #RRGGBBAA の形の色で書いてください")
        return v.upper()
    raise ActionError(f"{where}：{k} は、このツールでは扱わない型です")


def _num(v) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else str(v)


def plan(action: Mapping[str, Any], available: Sequence[str], schema) -> List[Dict[str, Any]]:
    """全部の手順を、再生する GIMP に聞いて確かめる。1 つでもだめなら、何もかけずに止める。

    schema(op) は、そのフィルターの設定の説明（filtercode と同じ形の dict のリスト）を返す関数。
    戻り値は [{"op", "title", "opacity", "values": [(名前, 型, 値)]}]。
    """
    avail = set(available)
    out = []
    for i, s in enumerate(action["steps"], 1):
        where = f"{i} 番目の手順（{s['op']}）"
        if s["op"] not in avail:
            near = difflib.get_close_matches(s["op"], list(avail), n=2, cutoff=0.7)
            tip = f"（近い名前：{'・'.join(near)}）" if near else ""
            raise ActionError(f"{where}：このフィルターは、この GIMP にありません{tip}")
        by = {d["name"]: d for d in schema(s["op"])}
        vals = []
        for k, v in s["values"].items():
            if k not in by:
                near = difflib.get_close_matches(k, list(by), n=2, cutoff=0.6)
                tip = f"（近い名前：{'・'.join(near)}）" if near else ""
                raise ActionError(f"{where}：「{k}」という設定はありません{tip}")
            vals.append((k, by[k]["type"], check_value(where, by[k], v)))
        out.append({"op": s["op"], "title": s["title"], "opacity": s["opacity"], "values": vals})
    return out


def describe(action: Mapping[str, Any]) -> List[str]:
    lines = [f"アクション「{action['name']}」：手順 {len(action['steps'])} 個"]
    for i, s in enumerate(action["steps"], 1):
        vals = "、".join(f"{k}={_show(v)}" for k, v in list(s["values"].items())[:6])
        more = f" ほか {len(s['values']) - 6} 個" if len(s["values"]) > 6 else ""
        op = f"、不透明度 {s['opacity']:g}" if s["opacity"] != 1 else ""
        lines.append(f"  {i}. {s['title']}（{s['op']}{op}）{vals}{more}")
    return lines


def _show(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return _num(v)
    return str(v)
