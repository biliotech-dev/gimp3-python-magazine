# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""SNS 向けの計算（セーフエリアと、プロフィールの格子投稿）。標準ライブラリだけで動く。

- 数字の決まり（プリセット）は、公式の説明にあるものだけを最初から入れる
- 公式の数字がないものは、利用者が JSON のレシピで書く。読むのは JSON だけ（T07）
- レシピの中の URL は記録するだけで、開かない（T13）
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .safety import check_image_size

MAX_RECIPE_BYTES = 64 * 1024
MAX_PRESETS = 20
RATIO_TOLERANCE = 0.01          # Meta の広告ガイドの「比率の許容誤差 1%」に合わせた目安

_ID = re.compile(r"[a-z0-9][a-z0-9\-]{0,39}")
_URL = re.compile(r"https://[A-Za-z0-9.\-]+(/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%\-]*)?")


class SnsRecipeError(ValueError):
    """レシピが決まりに合わないときのエラー。"""


@dataclass(frozen=True)
class SafePreset:
    id: str
    label: str
    canvas: Tuple[int, int]          # 基準の大きさ（幅, 高さ）
    margins: Tuple[float, float, float, float]   # 基準の大きさでの 上・下・左・右（px）
    source: str                      # 出典の URL（開かない。記録だけ）
    note: str


# ---- 公式の説明にある数字だけを、最初から入れる（2026-11-16 に確認） ----
BUILTIN_PRESETS: Dict[str, SafePreset] = {
    p.id: p for p in [
        SafePreset("instagram-stories-ad", "Instagram ストーリーズ広告（9:16）", (1440, 2560),
                   (2560 * 0.14, 2560 * 0.35, 1440 * 0.06, 1440 * 0.06),
                   "https://www.facebook.com/business/ads-guide/update/image/instagram-story",
                   "Meta の広告ガイド：上約14%・下約35%・左右約6%に重要な要素を置かない。広告向けの数字"),
        SafePreset("instagram-reels-ad", "Instagram リール広告（9:16）", (1440, 2560),
                   (2560 * 0.14, 2560 * 0.35, 1440 * 0.06, 1440 * 0.06),
                   "https://www.facebook.com/business/ads-guide/update/video/instagram-reels",
                   "Meta の広告ガイド：上 約14%・下 約35%・左右 約6%に重要な要素を置かない。リール広告向けの数字"),
        SafePreset("youtube-banner", "YouTube チャンネルバナー（16:9）", (2048, 1152),
                   ((1152 - 338) / 2, (1152 - 338) / 2, (2048 - 1235) / 2, (2048 - 1235) / 2),
                   "https://support.google.com/youtube/answer/10456525",
                   "YouTube ヘルプ：最小 2048x1152 で、文字とロゴの安全な範囲は 1235x338。"
                   "位置は書かれていないので、真ん中と仮定"),
        SafePreset("note-site-header", "note サイト作成のヘッダー（3:1・note pro）", (1920, 640),
                   (0.0, 0.0, 320.0, 320.0),
                   "https://www.help-note.com/hc/ja/articles/35992151352089",
                   "note ヘルプ：1920x640 のヘッダーは、スマートフォンでは中央の 1280x640 が表示される"),
    ]
}


def _reject_constant(name):
    raise SnsRecipeError(f"{name} は使えません")


def _no_duplicates(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise SnsRecipeError(f"項目「{k}」が2回書かれています")
        d[k] = v
    return d


def _load_json_text(text: str) -> Any:
    if len(text.encode("utf-8")) > MAX_RECIPE_BYTES:
        raise SnsRecipeError(f"レシピが大きすぎます（上限 {MAX_RECIPE_BYTES // 1024}KB）")
    try:
        return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_no_duplicates)
    except json.JSONDecodeError as e:
        raise SnsRecipeError(f"JSON の書き方が違います（{e.lineno}行目 {e.colno}文字目）") from None


def _read_file(path) -> str:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise SnsRecipeError("レシピのファイルが見つかりません（リンクは使えません）")
    if p.stat().st_size > MAX_RECIPE_BYTES:
        raise SnsRecipeError(f"レシピが大きすぎます（上限 {MAX_RECIPE_BYTES // 1024}KB）")
    return p.read_text(encoding="utf-8")


def _keys(where: str, d: Any, required, optional=()) -> Dict[str, Any]:
    if not isinstance(d, dict):
        raise SnsRecipeError(f"{where} は {{ }} の形で書いてください")
    unknown = set(d) - set(required) - set(optional)
    if unknown:
        raise SnsRecipeError(f"{where} に知らない項目「{sorted(unknown)[0]}」があります")
    missing = [k for k in required if k not in d]
    if missing:
        raise SnsRecipeError(f"{where} に「{missing[0]}」がありません")
    return d


def _int(where: str, v: Any, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise SnsRecipeError(f"{where} は整数で書いてください")
    if not lo <= v <= hi:
        raise SnsRecipeError(f"{where} は {lo}〜{hi} の範囲にしてください（いまは {v}）")
    return v


def _num(where: str, v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise SnsRecipeError(f"{where} は数字で書いてください")
    if not lo <= v <= hi:
        raise SnsRecipeError(f"{where} は {lo:g}〜{hi:g} の範囲にしてください（いまは {v:g}）")
    return float(v)


def _text(where: str, v: Any, limit: int) -> str:
    if not isinstance(v, str) or len(v) > limit or any(not c.isprintable() for c in v):
        raise SnsRecipeError(f"{where} は {limit} 文字以内の、制御文字を含まない文字にしてください")
    return v


def _size(where: str, v: Any, lo: int, hi: int) -> Tuple[int, int]:
    if not isinstance(v, list) or len(v) != 2:
        raise SnsRecipeError(f"{where} は [幅, 高さ] の形で書いてください")
    return _int(f"{where}[0]", v[0], lo, hi), _int(f"{where}[1]", v[1], lo, hi)


# ---- セーフエリアのレシピ ---------------------------------------------------

def validate_safe_recipe(data: Any) -> Dict[str, SafePreset]:
    _keys("レシピ全体", data, ("version", "presets"), ("name",))
    if data["version"] != 1:
        raise SnsRecipeError("version は 1 にしてください")
    if "name" in data:
        _text("name", data["name"], 60)
    items = data["presets"]
    if not isinstance(items, list) or not 0 < len(items) <= MAX_PRESETS:
        raise SnsRecipeError(f"presets は 1〜{MAX_PRESETS} 個のリストにしてください")
    out: Dict[str, SafePreset] = {}
    for i, p in enumerate(items):
        w = f"presets[{i}]"
        _keys(w, p, ("id", "label", "canvas", "unit", "safe"), ("source", "note"))
        pid = p["id"]
        if not isinstance(pid, str) or not _ID.fullmatch(pid):
            raise SnsRecipeError(f"{w}.id は英小文字・数字・- の40文字以内にしてください")
        if pid in out:
            raise SnsRecipeError(f"{w}.id「{pid}」が重なっています")
        label = _text(f"{w}.label", p["label"], 60)
        cw, ch = _size(f"{w}.canvas", p["canvas"], 16, 30000)
        unit = p["unit"]
        if unit not in ("px", "percent"):
            raise SnsRecipeError(f"{w}.unit は px か percent にしてください")
        safe = _keys(f"{w}.safe", p["safe"], ("top", "bottom", "left", "right"))
        if unit == "percent":
            t, b = (_num(f"{w}.safe.{k}", safe[k], 0, 100) * ch / 100 for k in ("top", "bottom"))
            le, r = (_num(f"{w}.safe.{k}", safe[k], 0, 100) * cw / 100 for k in ("left", "right"))
        else:
            t, b = (_num(f"{w}.safe.{k}", safe[k], 0, ch) for k in ("top", "bottom"))
            le, r = (_num(f"{w}.safe.{k}", safe[k], 0, cw) for k in ("left", "right"))
        if t + b >= ch or le + r >= cw:
            raise SnsRecipeError(f"{w}.safe：安全な範囲が残りません（上下・左右の合計が大きすぎます）")
        source = p.get("source", "")
        if source and (not isinstance(source, str) or len(source) > 300 or not _URL.fullmatch(source)):
            raise SnsRecipeError(f"{w}.source は https:// で始まる URL（300文字以内）にしてください")
        note = _text(f"{w}.note", p.get("note", ""), 200)
        out[pid] = SafePreset(pid, label, (cw, ch), (t, b, le, r), source, note)
    return out


def load_safe_recipe_text(text: str) -> Dict[str, SafePreset]:
    return validate_safe_recipe(_load_json_text(text))


def load_safe_recipe_file(path) -> Dict[str, SafePreset]:
    return load_safe_recipe_text(_read_file(path))


def pick_preset(presets: Dict[str, SafePreset], preset_id: str) -> SafePreset:
    """id で選ぶ。id が空で、プリセットが1つだけならそれを使う。"""
    if not preset_id:
        if len(presets) == 1:
            return next(iter(presets.values()))
        raise SnsRecipeError("プリセットの id を書いてください。使える id：" + ", ".join(presets))
    if preset_id not in presets:
        raise SnsRecipeError(f"id「{preset_id[:40]}」がありません。使える id：" + ", ".join(presets))
    return presets[preset_id]


def ratio_differs(width: int, height: int, preset: SafePreset,
                  tolerance: float = RATIO_TOLERANCE) -> bool:
    cw, ch = preset.canvas
    return abs((width / height) / (cw / ch) - 1.0) > tolerance


def safe_rect(width: int, height: int, preset: SafePreset) -> Tuple[int, int, int, int]:
    """画像の大きさに合わせた安全な範囲 (x, y, w, h)。縦横それぞれの比で拡大・縮小する。

    はみ出しを見落とさないよう、端は内側に丸める。
    """
    if width <= 0 or height <= 0:
        raise ValueError("幅と高さは1以上にしてください")
    cw, ch = preset.canvas
    t, b, le, r = preset.margins          # 基準の大きさでの 上・下・左・右（px）
    sx, sy = width / cw, height / ch      # 横と縦の比率は、別々に計算する
    x0, y0 = math.ceil(le * sx - 1e-9), math.ceil(t * sy - 1e-9)
    x1, y1 = math.floor(width - r * sx + 1e-9), math.floor(height - b * sy + 1e-9)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("安全な範囲が残りません")
    return x0, y0, x1 - x0, y1 - y0


def outside_sides(box: Tuple[int, int, int, int], rect: Tuple[int, int, int, int]) -> List[str]:
    """box（中身の範囲）が rect（安全な範囲）からはみ出している辺の名前。"""
    bx, by, bw, bh = box
    rx, ry, rw, rh = rect
    sides = []
    if by < ry:
        sides.append("上")
    if by + bh > ry + rh:
        sides.append("下")
    if bx < rx:
        sides.append("左")
    if bx + bw > rx + rw:
        sides.append("右")
    return sides


def bands(width: int, height: int, rect: Tuple[int, int, int, int]):
    """安全な範囲の外側を、重ならない4つの帯 (名前, x, y, w, h) にする。幅0の帯は返さない。"""
    rx, ry, rw, rh = rect
    out = [("上", 0, 0, width, ry), ("下", 0, ry + rh, width, height - ry - rh),
           ("左", 0, ry, rx, rh), ("右", rx + rw, ry, width - rx - rw, rh)]
    return [b for b in out if b[3] > 0 and b[4] > 0]


# ---- プロフィールの格子投稿 -------------------------------------------------

@dataclass(frozen=True)
class GridSpec:
    tile: Tuple[int, int]
    columns: int
    rows: int
    gap: int
    label: str


# 公式の説明で比率の数字を確かめられなかったので、レシピで変えられるようにしている
BUILTIN_GRIDS = {
    "3x4": GridSpec((1080, 1440), 3, 3, 0, "縦長 3:4（1080x1440）"),
    "1x1": GridSpec((1080, 1080), 3, 3, 0, "正方形 1:1（1080x1080）"),
}
MAX_TILE_SIDE = 4000
MAX_ROWS = 10
MAX_COLUMNS = 6


def validate_grid_recipe(data: Any) -> GridSpec:
    _keys("レシピ全体", data, ("version", "tile"), ("columns", "rows", "gap", "name", "note"))
    if data["version"] != 1:
        raise SnsRecipeError("version は 1 にしてください")
    tw, th = _size("tile", data["tile"], 100, MAX_TILE_SIDE)
    cols = _int("columns", data.get("columns", 3), 1, MAX_COLUMNS)
    rows = _int("rows", data.get("rows", 3), 1, MAX_ROWS)
    gap = _int("gap", data.get("gap", 0), 0, 200)
    name = _text("name", data.get("name", "レシピ"), 60)
    _text("note", data.get("note", ""), 200)
    spec = GridSpec((tw, th), cols, rows, gap, name)
    check_image_size(*sheet_size(spec))
    return spec


def load_grid_recipe_text(text: str) -> GridSpec:
    return validate_grid_recipe(_load_json_text(text))


def load_grid_recipe_file(path) -> GridSpec:
    return load_grid_recipe_text(_read_file(path))


def with_rows(spec: GridSpec, rows: int) -> GridSpec:
    if not 1 <= rows <= MAX_ROWS:
        raise ValueError(f"行の数は 1〜{MAX_ROWS} にしてください")
    return GridSpec(spec.tile, spec.columns, rows, spec.gap, spec.label)


def sheet_size(spec: GridSpec) -> Tuple[int, int]:
    """全体の大きさ（すきまも含む）。"""
    tw, th = spec.tile
    return (spec.columns * tw + (spec.columns - 1) * spec.gap,
            spec.rows * th + (spec.rows - 1) * spec.gap)


def crop_box(width: int, height: int, sheet_w: int, sheet_h: int) -> Tuple[int, int, int, int]:
    """元の画像から、全体の比率で真ん中を切り抜く範囲 (x, y, w, h)。"""
    if width * sheet_h > height * sheet_w:          # 元が横に長い → 左右を削る
        w = max(1, round(height * sheet_w / sheet_h))
        return (width - w) // 2, 0, w, height
    h = max(1, round(width * sheet_h / sheet_w))     # 元が縦に長い → 上下を削る
    return 0, (height - h) // 2, width, h


def tiles(spec: GridSpec):
    """投稿する順番に並べた、各マスの (投稿の番号, 行, 列, x, y)。

    プロフィールでは新しい投稿が左上に来るので、右下のマスから先に投稿する。
    """
    tw, th = spec.tile
    cells = [(r, c) for r in range(spec.rows) for c in range(spec.columns)]
    out = []
    for n, (r, c) in enumerate(reversed(cells), start=1):
        out.append((n, r + 1, c + 1, c * (tw + spec.gap), r * (th + spec.gap)))
    return out
