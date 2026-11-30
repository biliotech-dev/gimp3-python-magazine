# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""レイヤースタイルのプリセット（core.layerstyle）。ステップ3-13 レイヤースタイル。

- 影・光彩・境界線・ベベルの 4 つを、GIMP 3.2 に入っている GEGL のフィルターで作る
  （影・光彩・境界線は gegl:dropshadow、ベベルは gegl:bevel）
- 4 つの組み合わせを「プリセット」として JSON に書き、読み直して 1 回でかけられるようにする
- かける順番は、ベベル → 境界線 → 光彩 → 影 に決めてある（影を先にすると、境界線が影のまわりにもつく）
- ベベルの半径は 8 まで（gegl:bevel が受けつけるのは 1〜8。12 を入れると、警告だけで最初の 3 のままになる。審査での実測）
- 値には上限がある。gegl:dropshadow の位置やぼかしには上限がなく、大きな値を入れると、
  レイヤーがその分だけ広がる（100×60 のレイヤーが 3100×3060 になった）
- この部品は GIMP なしで動く。どのフィルターを、どの順番で、どの値で足すかを決めるだけ
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Mapping, Tuple

PREFIX = "GPM スタイル"
FORMAT = "gpm-style"
VERSION = 1
MAX_BYTES = 16 * 1024
MAX_NAME = 60
ORDER = ("bevel", "stroke", "glow", "shadow")          # かける順番
LABELS = {"bevel": "ベベル", "stroke": "境界線", "glow": "光彩", "shadow": "影"}
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
# 効果ごとの項目：名前 → (いちばん小さい値, いちばん大きい値, 整数か)。color は "#rrggbb"
FIELDS: Dict[str, Dict[str, Tuple[float, float, bool]]] = {
    "bevel": {"radius": (1, 8, False), "depth": (1, 100, True), "elevation": (0, 90, False),
              "azimuth": (0, 360, False)},
    "stroke": {"width": (1, 20, False), "opacity": (0, 1, False)},
    "glow": {"size": (0, 20, False), "blur": (0, 40, False), "opacity": (0, 1, False)},
    "shadow": {"x": (-40, 40, False), "y": (-40, 40, False), "blur": (0, 40, False), "opacity": (0, 1, False)},
}
HAS_COLOR = ("stroke", "glow", "shadow")
# 項目 → GEGL の操作と設定の名前（GIMP のテストで、FIELDS の範囲が GEGL の受けつける範囲の中にあるかを確かめる）
GEGL_KEYS: Dict[str, Tuple[str, Dict[str, str]]] = {
    "bevel": ("gegl:bevel", {"radius": "radius", "depth": "depth", "elevation": "elevation", "azimuth": "azimuth"}),
    "stroke": ("gegl:dropshadow", {"width": "grow-radius", "opacity": "opacity"}),
    "glow": ("gegl:dropshadow", {"size": "grow-radius", "blur": "radius", "opacity": "opacity"}),
    "shadow": ("gegl:dropshadow", {"x": "x", "y": "y", "blur": "radius", "opacity": "opacity"}),
}
MAX_DIGITS = 400                # 整数の桁の上限（これより長い数は、範囲を見る前に断る）

BUILTIN: Dict[str, Dict[str, Any]] = {
    "headline": {"format": FORMAT, "version": VERSION, "name": "見出し（白フチ＋影）", "effects": {
        "stroke": {"width": 4, "opacity": 1.0, "color": "#ffffff"},
        "shadow": {"x": 6, "y": 6, "blur": 3, "opacity": 0.6, "color": "#000000"}}},
    "neon": {"format": FORMAT, "version": VERSION, "name": "ネオン（光彩）", "effects": {
        "stroke": {"width": 1, "opacity": 1.0, "color": "#fff6c8"},
        "glow": {"size": 3, "blur": 8, "opacity": 0.9, "color": "#ffd23f"}}},
    "button": {"format": FORMAT, "version": VERSION, "name": "ボタン（ベベル＋影）", "effects": {
        "bevel": {"radius": 4, "depth": 40, "elevation": 30, "azimuth": 120},
        "shadow": {"x": 0, "y": 4, "blur": 4, "opacity": 0.5, "color": "#000000"}}},
}


class StyleError(ValueError):
    pass


# ---- 色（GEGL の色は、明るさがまっすぐな値で持つ）

def hex_to_linear(h: str) -> Tuple[float, float, float]:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return tuple(lin(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5))  # type: ignore[return-value]


def linear_to_hex(rgb) -> str:
    def enc(v: float) -> int:
        v = min(max(float(v), 0.0), 1.0)
        s = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
        return int(round(s * 255))
    return "#" + "".join(f"{enc(v):02x}" for v in list(rgb)[:3])


# ---- 確かめる

def _number(v: Any, what: str, lo: float, hi: float, integer: bool) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise StyleError(f"{what} は数で書いてください")
    if isinstance(v, int) and len(str(abs(v))) > MAX_DIGITS:
        raise StyleError(f"{what} の数が長すぎます（{MAX_DIGITS} 桁まで）")
    if isinstance(v, float) and not math.isfinite(v):
        raise StyleError(f"{what} は数で書いてください")
    if not lo <= v <= hi:
        shown = f"{v:g}" if isinstance(v, float) or abs(v) < 10 ** 15 else f"{str(v)[:6]}…（{len(str(abs(v)))} 桁）"
        raise StyleError(f"{what} が範囲の外です（{shown}。{lo:g}〜{hi:g}）")
    if integer and v != int(v):
        raise StyleError(f"{what} は整数で書いてください")
    return int(v) if integer else float(v)


def check(preset: Any) -> Dict[str, Any]:
    """プリセットの形と値を確かめて、きれいにしたものを返す。知らない項目・範囲の外は断る。"""
    if not isinstance(preset, dict):
        raise StyleError("プリセットの形が違います")
    extra = set(preset) - {"format", "version", "name", "effects"}
    if extra:
        raise StyleError(f"知らない項目があります：{'・'.join(sorted(extra))}")
    if preset.get("format") != FORMAT or preset.get("version") != VERSION:
        raise StyleError(f"GPM のスタイルのファイルではありません（format が {FORMAT}、version が {VERSION}）")
    name = preset.get("name", "")
    if not isinstance(name, str) or len(name) > MAX_NAME or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise StyleError(f"名前は {MAX_NAME} 文字までの、改行のない文字にしてください")
    effects = preset.get("effects")
    if not isinstance(effects, dict) or not effects:
        raise StyleError("効果が 1 つもありません")
    out: Dict[str, Dict[str, Any]] = {}
    for kind, vals in effects.items():
        if kind not in FIELDS:
            raise StyleError(f"知らない効果です：{kind}（使えるのは {'・'.join(ORDER)}）")
        if not isinstance(vals, dict):
            raise StyleError(f"{kind} の形が違います")
        allowed = set(FIELDS[kind]) | ({"color"} if kind in HAS_COLOR else set())
        extra = set(vals) - allowed
        if extra:
            raise StyleError(f"{kind} に知らない項目があります：{'・'.join(sorted(extra))}")
        missing = allowed - set(vals)
        if missing:
            raise StyleError(f"{kind} に足りない項目があります：{'・'.join(sorted(missing))}")
        e: Dict[str, Any] = {}
        for key, (lo, hi, integer) in FIELDS[kind].items():
            e[key] = _number(vals[key], f"{kind}.{key}", lo, hi, integer)
        if kind in HAS_COLOR:
            c = vals["color"]
            if not isinstance(c, str) or not COLOR_RE.fullmatch(c):
                raise StyleError(f"{kind}.color は #rrggbb の形で書いてください")
            e["color"] = c.lower()
        out[kind] = e
    return {"format": FORMAT, "version": VERSION, "name": name.strip(), "effects": out}


def _reject_constant(name):
    raise StyleError(f"{name} は使えません（ふつうの数で書いてください）")


def _no_dup_keys(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise StyleError(f"同じ項目「{k}」が 2 回あります")
        d[k] = v
    return d


def load_text(text: str) -> Dict[str, Any]:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise StyleError(f"スタイルのファイルが大きすぎます（上限 {MAX_BYTES // 1024}KB）")
    try:
        data = json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_dup_keys)
    except json.JSONDecodeError as e:
        raise StyleError(f"JSON の書き方が違います（{e.lineno} 行目 {e.colno} 文字目）") from None
    except RecursionError:
        raise StyleError("入れ子が深すぎます") from None
    except StyleError:
        raise
    except ValueError:                       # 4300 桁を超える整数など（Python の上限）
        raise StyleError(f"数が長すぎます（{MAX_DIGITS} 桁まで）") from None
    return check(data)


def dump(preset: Mapping[str, Any]) -> str:
    return json.dumps(check(dict(preset)), ensure_ascii=False, indent=2) + "\n"


def file_name(name: str) -> str:
    stem = re.sub(r"[^0-9A-Za-z_-]+", "-", name).strip("-")[:40] or "style"
    return f"{stem}.gpm-style.json"


# ---- GIMP のフィルターにする・フィルターから読む

def filter_name(kind: str) -> str:
    return f"{PREFIX}：{LABELS[kind]}"


def kind_of(name: str):
    for k in ORDER:
        if name == filter_name(k):
            return k
    return None


def is_ours(name: str) -> bool:
    return kind_of(name or "") is not None


def plan(preset: Mapping[str, Any], order=ORDER) -> List[Tuple[str, str, Dict[str, Any]]]:
    """(フィルターの名前, GEGL の操作, 設定) を、かける順に返す。色は "#rrggbb" のまま（GIMP 側で色にする）。"""
    effects = check(dict(preset))["effects"]
    steps = []
    for kind in order:
        if kind not in effects:
            continue
        e = effects[kind]
        if kind == "bevel":
            op, props = "gegl:bevel", {"radius": e["radius"], "depth": e["depth"],
                                       "elevation": e["elevation"], "azimuth": e["azimuth"]}
        elif kind == "stroke":
            op, props = "gegl:dropshadow", {"x": 0.0, "y": 0.0, "radius": 0.0, "grow-radius": e["width"],
                                            "opacity": e["opacity"], "color": e["color"]}
        elif kind == "glow":
            op, props = "gegl:dropshadow", {"x": 0.0, "y": 0.0, "radius": e["blur"], "grow-radius": e["size"],
                                            "opacity": e["opacity"], "color": e["color"]}
        else:
            op, props = "gegl:dropshadow", {"x": e["x"], "y": e["y"], "radius": e["blur"], "grow-radius": 0.0,
                                            "opacity": e["opacity"], "color": e["color"]}
        steps.append((filter_name(kind), op, props))
    return steps


def from_filters(name: str, filters) -> Dict[str, Any]:
    """レイヤーから読んだ自分のフィルター [(フィルターの名前, 設定)] を、プリセットに戻す。色は "#rrggbb"。"""
    effects: Dict[str, Dict[str, Any]] = {}
    for fname, p in filters:
        kind = kind_of(fname)
        if kind is None:
            continue
        if kind == "bevel":
            e = {"radius": p["radius"], "depth": p["depth"], "elevation": p["elevation"], "azimuth": p["azimuth"]}
        elif kind == "stroke":
            e = {"width": p["grow-radius"], "opacity": p["opacity"], "color": p["color"]}
        elif kind == "glow":
            e = {"size": p["grow-radius"], "blur": p["radius"], "opacity": p["opacity"], "color": p["color"]}
        else:
            e = {"x": p["x"], "y": p["y"], "blur": p["radius"], "opacity": p["opacity"], "color": p["color"]}
        effects[kind] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in e.items()}
    if not effects:
        raise StyleError("このレイヤーには、このツールでかけたスタイルがありません")
    return check({"format": FORMAT, "version": VERSION, "name": name, "effects": effects})


def reach(preset: Mapping[str, Any]) -> int:
    """効果が、元の形の外へ何画素まで広がりうるか（ぼかしは 3 倍まで見る）。"""
    e = check(dict(preset))["effects"]
    r = e["stroke"]["width"] if "stroke" in e else 0.0
    out = r
    if "glow" in e:
        out = max(out, r + e["glow"]["size"] + 3 * e["glow"]["blur"])
    if "shadow" in e:
        s = e["shadow"]
        out = max(out, r + max(abs(s["x"]), abs(s["y"])) + 3 * s["blur"])
    if "bevel" in e:
        out = max(out, e["bevel"]["radius"])
    return int(math.ceil(out))


def describe(preset: Mapping[str, Any]) -> List[str]:
    p = check(dict(preset))
    lines = []
    for kind in ORDER:
        if kind in p["effects"]:
            vals = p["effects"][kind]
            lines.append(f"  {LABELS[kind]}：" + "・".join(f"{k} {v:g}" if not isinstance(v, str) else f"{k} {v}"
                                                         for k, v in vals.items()))
    return lines
