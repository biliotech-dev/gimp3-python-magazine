# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""透かし（文字・ロゴ）の決まり（core.recipe・core.text）。標準ライブラリだけで動く。

ステップ2-5（透かし）で使う。

- 透かしの設定を JSON の「透かしプリセット」に書く。知らない項目・範囲外の値・2 回書きは断る（T07）
- 大きさと余白は、画像の短い辺に対する % で決める（画像の大きさが違っても、見え方をそろえる）
- ロゴは、プリセットと同じフォルダにあるファイルの名前だけを受け付ける。
  区切り（/ や \\）・「..」・リンクは断る（T04）
- 敷きつめ（tile）の位置を計算する。数に上限をつける（T03）
- フォルダにまとめて入れるとき、ロゴのファイルと、中身がロゴと同じファイルは飛ばす（ロゴに透かしが入るのを防ぐ）
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import strictjson
from .export import IMAGE_EXTS
from .text import TextError, check_color, check_user_text

MAX_PRESET_BYTES = 16 * 1024
MAX_TEXT = 60
MAX_LOGO_SIDE = 4000
MAX_TILES = 2000
LOGO_EXTS = (".png", ".jpg", ".jpeg", ".webp")
POSITIONS = ("top-left", "top", "top-right", "left", "center", "right",
             "bottom-left", "bottom", "bottom-right", "tile")
POSITION_NAMES = {"top-left": "左上", "top": "上", "top-right": "右上", "left": "左", "center": "真ん中",
                  "right": "右", "bottom-left": "左下", "bottom": "下", "bottom-right": "右下",
                  "tile": "敷きつめ"}
FORMATS = ("jpeg", "png", "webp")
RecipeError = strictjson.RecipeError


def _int(where, v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise RecipeError(f"{where} は整数で書いてください")
    if not lo <= v <= hi:
        raise RecipeError(f"{where} は {lo}〜{hi} の範囲にしてください（いまは {v}）")
    return v


@dataclass(frozen=True)
class Preset:
    text: str
    logo: Optional[Path]
    position: str
    size: int          # 短い辺に対する %（文字の高さ・ロゴの高さ）
    opacity: int       # 5〜100
    margin: int        # 短い辺に対する %（端からの余白）
    gap: int           # 敷きつめのすき間（透かしの大きさに対する %）
    color: str
    fmt: str
    quality: int
    suffix: str


def check_logo_name(base: Path, name: Any) -> Path:
    """プリセットと同じフォルダの、ロゴのファイルを返す。外を指す名前やリンクは断る。"""
    if not isinstance(name, str) or not name or len(name) > 100:
        raise RecipeError("logo は 100 文字までのファイル名で書いてください")
    if "/" in name or "\\" in name or name in (".", "..") or name.startswith("."):
        raise RecipeError("logo には、プリセットと同じフォルダにあるファイルの名前だけを書いてください")
    if Path(name).suffix.lower() not in LOGO_EXTS:
        raise RecipeError("logo は PNG・JPEG・WebP にしてください")
    p = Path(base) / name
    if p.is_symlink() or not p.is_file():
        raise RecipeError(f"ロゴのファイルが見つかりません（リンクは使えません）: {name}")
    if p.resolve().parent != Path(base).resolve():
        raise RecipeError("ロゴは、プリセットと同じフォルダに置いてください")
    return p


def validate_preset(data: Any, base: Optional[Path] = None) -> Preset:
    """透かしプリセットを調べる。base はプリセットのあるフォルダ（ロゴを探す場所）。"""
    d = strictjson.keys("プリセット", data, ("position",),
                        ("text", "logo", "size", "opacity", "margin", "gap", "color", "output", "name"))
    name = d.get("name", "")
    if not isinstance(name, str) or len(name) > 60:
        raise RecipeError("name は 60 文字までの文字にしてください")
    text = d.get("text", "")
    try:
        text = check_user_text("text", text, MAX_TEXT, allow_empty=True)
        color = check_color(d.get("color", "#FFFFFF")).upper()
    except TextError as e:
        raise RecipeError(str(e)) from None
    logo = None
    if "logo" in d:
        if base is None:
            raise RecipeError("ロゴを使うときは、プリセットをファイルから読んでください")
        logo = check_logo_name(base, d["logo"])
    if not text.strip() and logo is None:
        raise RecipeError("text か logo の、どちらかは書いてください")
    if d["position"] not in POSITIONS:
        raise RecipeError(f"position は {', '.join(POSITIONS)} のどれかにしてください")
    out = strictjson.keys("output", d.get("output", {"format": "jpeg"}), ("format",), ("quality", "suffix"))
    if out["format"] not in FORMATS:
        raise RecipeError(f"output.format は {', '.join(FORMATS)} のどれかにしてください")
    suffix = out.get("suffix", "-wm")
    if not isinstance(suffix, str) or len(suffix) > 30 or any(
            not (c.isascii() and (c.isalnum() or c in "_-")) for c in suffix):
        raise RecipeError("output.suffix は英数字・_・- の30文字以内にしてください")
    return Preset(text=text, logo=logo, position=d["position"],
                  size=_int("size", d.get("size", 5), 1, 50),
                  opacity=_int("opacity", d.get("opacity", 50), 5, 100),
                  margin=_int("margin", d.get("margin", 3), 0, 20),
                  gap=_int("gap", d.get("gap", 100), 10, 400),
                  color=color, fmt=out["format"], quality=_int("output.quality", out.get("quality", 90), 1, 100),
                  suffix=suffix)


def load_preset_text(text: str, base: Optional[Path] = None) -> Preset:
    return validate_preset(strictjson.load_json_text(text, MAX_PRESET_BYTES), base)


def load_preset_file(path) -> Preset:
    p = Path(path)
    return load_preset_text(strictjson.read_text_file(p, MAX_PRESET_BYTES), p.parent)


def pct_px(short_edge: int, pct: int) -> int:
    """短い辺の pct %（1px 以上）。"""
    return max(1, round(short_edge * pct / 100))


def anchor_xy(width: int, height: int, mark_w: int, mark_h: int, position: str, margin: int) -> Tuple[int, int]:
    """透かし（mark_w × mark_h）を置く左上の座標。margin は端からの余白（px）。"""
    if position not in POSITIONS or position == "tile":
        raise ValueError("置く場所が正しくありません")
    col = 0 if position.endswith("left") or position == "left" else (
        2 if position.endswith("right") or position == "right" else 1)
    row = 0 if position.startswith("top") else (2 if position.startswith("bottom") else 1)
    xs = (margin, (width - mark_w) // 2, width - mark_w - margin)
    ys = (margin, (height - mark_h) // 2, height - mark_h - margin)
    return xs[col], ys[row]


def tile_xy(width: int, height: int, mark_w: int, mark_h: int, gap_pct: int) -> List[Tuple[int, int]]:
    """敷きつめる左上の座標。1 段ごとに半分ずらす（れんが積み）。画像の外に少しはみ出す位置も含む。"""
    if min(width, height, mark_w, mark_h) <= 0:
        raise ValueError("大きさは1以上にしてください")
    step_x = mark_w + max(1, round(mark_w * gap_pct / 100))
    step_y = mark_h + max(1, round(mark_h * gap_pct / 100))
    cols = width // step_x + 2
    rows = height // step_y + 2
    if cols * rows > MAX_TILES:
        raise ValueError(f"敷きつめる数が多すぎます（{cols * rows} 個。上限 {MAX_TILES}）。size か gap を大きくしてください")
    out = []
    for r in range(rows):
        shift = (step_x // 2) if r % 2 else 0
        for c in range(-1, cols):
            x, y = c * step_x + shift, r * step_y
            if x + mark_w > 0 and x < width and y < height:
                out.append((x, y))
    return out


def clip_rect(x: int, y: int, w: int, h: int, width: int, height: int):
    """(x, y, w, h) を画像の中に切りつめる。(元の中の左上 sx, sy, 置く先 dx, dy, 幅, 高さ) か、外なら None。"""
    dx, dy = max(0, x), max(0, y)
    x2, y2 = min(width, x + w), min(height, y + h)
    if x2 <= dx or y2 <= dy:
        return None
    return dx - x, dy - y, dx, dy, x2 - dx, y2 - dy


def describe(p: Preset) -> str:
    what = "・".join(([f"文字「{p.text}」"] if p.text.strip() else []) + (["ロゴ"] if p.logo else []))
    return f"{what}／{POSITION_NAMES[p.position]}／大きさ {p.size}%／不透明度 {p.opacity}%"


LOGO_SKIP_SELF = "透かしに使うロゴのファイルなので飛ばしました（ロゴに透かしが入るのを防ぐため）"
LOGO_SKIP_SAME = "透かしに使うロゴと中身が同じファイルなので飛ばしました（ロゴに透かしが入るのを防ぐため）"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def split_logo_files(base, files: List[Path], logo: Optional[Path]) -> Tuple[List[Path], List[Tuple[str, str]]]:
    """入力のフォルダ base の画像 files（base からの相対パス）から、ロゴそのものと、
    中身がロゴとバイト単位で同じファイルを除く。(残すもの, [(相対パス, 理由)]) を返す。"""
    if logo is None:
        return list(files), []
    base = Path(base).resolve()
    logo = Path(logo).resolve()
    logo_size = logo.stat().st_size
    logo_hash = None
    keep: List[Path] = []
    skipped: List[Tuple[str, str]] = []
    for rel in files:
        p = (base / rel).resolve()
        if p == logo:
            skipped.append((rel.as_posix(), LOGO_SKIP_SELF))
            continue
        if p.stat().st_size == logo_size:          # 大きさが同じときだけ中身を比べる
            if logo_hash is None:
                logo_hash = _sha256(logo)
            if _sha256(p) == logo_hash:
                skipped.append((rel.as_posix(), LOGO_SKIP_SAME))
                continue
        keep.append(rel)
    return keep, skipped
