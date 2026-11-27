# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""フォルダの一括処理（core.recipe）。標準ライブラリだけで動く。

ステップ2-3（一括処理）で使う。

- 手順（縮める・調整・白黒・枠・背景）を JSON の「一括レシピ」で決める。知らない項目は断る（T07）
- サブフォルダにも入る（3 階層まで）。リンクは、ファイルもフォルダも飛ばす（T04）
- 保存先が入力の中、入力が保存先の中、のどちらも断る（書き出したものを、次にまた処理しないため）
- 保存先では、入力と同じフォルダの形を作る（同じ名前のファイルが混ざらないように）
- 試し運転：ファイルの先頭だけを読んで、できあがりの大きさを計算する（開かない・書かない）。
  JPEG の「向き」の情報も読み、縦に回して見せる写真は縦横を入れ替えてから計算する
- 「.」で始まる名前（隠しファイル・隠しフォルダ）は処理せず、飛ばしたものの一覧に理由を書く
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import adjust, layout, strictjson
from .export import IMAGE_EXTS, MAX_FILE_BYTES, MAX_FILES, natural_key
from .safety import safe_filename

MAX_BATCH_BYTES = 64 * 1024
MAX_STEPS = 10
MAX_DEPTH = 3                     # 入力のフォルダの下、3 階層まで
FORMATS = ("jpeg", "png", "webp")
STEP_NAMES = {"resize": "縮める", "adjust": "調整", "grayscale": "白黒", "border": "枠", "flatten": "背景を塗る"}
RecipeError = strictjson.RecipeError


def _int(where, v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise RecipeError(f"{where} は整数で書いてください")
    if not lo <= v <= hi:
        raise RecipeError(f"{where} は {lo}〜{hi} の範囲にしてください（いまは {v}）")
    return v


def _color(where, v):
    if not isinstance(v, str) or len(v) != 7 or v[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in v[1:]):
        raise RecipeError(f"{where} は #RRGGBB の形で書いてください")
    return v.upper()


def _step(where: str, d: Any) -> Dict[str, Any]:
    if not isinstance(d, dict) or "do" not in d:
        raise RecipeError(f"{where} には「do」（することの名前）を書いてください")
    do = d["do"]
    if do not in STEP_NAMES:
        raise RecipeError(f"{where} の do は {', '.join(STEP_NAMES)} のどれかにしてください")
    if do == "resize":
        strictjson.keys(where, d, ("do", "long_edge"), ("allow_upscale",))
        return {"do": do, "long_edge": _int(f"{where}.long_edge", d["long_edge"], 16, 10000),
                "allow_upscale": strictjson.boolean(f"{where}.allow_upscale", d.get("allow_upscale", False))}
    if do == "adjust":
        strictjson.keys(where, d, ("do", "kind", "strength"))
        if d["kind"] not in adjust.PRESETS:
            raise RecipeError(f"{where}.kind は {', '.join(adjust.PRESETS)} のどれかにしてください")
        try:
            s = adjust.check_strength(d["strength"])
        except ValueError as e:
            raise RecipeError(f"{where}.strength：{e}") from None
        return {"do": do, "kind": d["kind"], "strength": s}
    if do == "grayscale":
        strictjson.keys(where, d, ("do",))
        return {"do": do}
    if do == "border":
        strictjson.keys(where, d, ("do", "px"), ("color",))
        return {"do": do, "px": _int(f"{where}.px", d["px"], 1, 500),
                "color": _color(f"{where}.color", d.get("color", "#FFFFFF"))}
    strictjson.keys(where, d, ("do",), ("color",))
    return {"do": do, "color": _color(f"{where}.color", d.get("color", "#FFFFFF"))}


def validate_batch(data: Any) -> Dict[str, Any]:
    """一括レシピを調べて、決まった形にして返す。"""
    strictjson.keys("レシピ", data, ("steps", "output"), ("name",))
    name = data.get("name", "")
    if not isinstance(name, str) or len(name) > 60:
        raise RecipeError("name は 60 文字までの文字にしてください")
    steps = strictjson.array("steps", data["steps"], MAX_STEPS)
    if not steps:
        raise RecipeError("steps に、することを1つ以上書いてください")
    out = strictjson.keys("output", data["output"], ("format",), ("quality", "suffix"))
    if out["format"] not in FORMATS:
        raise RecipeError(f"output.format は {', '.join(FORMATS)} のどれかにしてください")
    suffix = out.get("suffix", "")
    if not isinstance(suffix, str) or len(suffix) > 30 or any(not (c.isascii() and (c.isalnum() or c in "_-")) for c in suffix):
        raise RecipeError("output.suffix は英数字・_・- の30文字以内にしてください")
    return {"name": name,
            "steps": [_step(f"steps[{i}]", s) for i, s in enumerate(steps)],
            "output": {"format": out["format"], "quality": _int("output.quality", out.get("quality", 85), 1, 100),
                       "suffix": suffix}}


def load_batch_text(text: str) -> Dict[str, Any]:
    return validate_batch(strictjson.load_json_text(text, MAX_BATCH_BYTES))


def load_batch_file(path) -> Dict[str, Any]:
    return load_batch_text(strictjson.read_text_file(path, MAX_BATCH_BYTES))


def check_folders(in_dir, out_dir) -> Tuple[Path, Path]:
    """入力と保存先を確かめる。同じ・入れ子（どちらがどちらの中でも）は断る。リンクも断る。"""
    if in_dir is None or out_dir is None:
        raise ValueError("入力のフォルダと保存先のフォルダを、両方選んでください")
    for p, label in ((Path(in_dir), "入力"), (Path(out_dir), "保存先")):
        if p.is_symlink() or not p.is_dir():
            raise ValueError(f"{label}のフォルダが見つかりません（リンクは使えません）: {p.name}")
    src, dst = Path(in_dir).resolve(), Path(out_dir).resolve()
    if src == dst:
        raise ValueError("入力と保存先は、別のフォルダにしてください（元の画像を守るため）")
    if src in dst.parents:
        raise ValueError("保存先が、入力のフォルダの中にあります。次に動かしたとき、書き出した画像まで処理してしまいます")
    if dst in src.parents:
        raise ValueError("入力のフォルダが、保存先の中にあります。別の場所にしてください")
    return src, dst


def walk_images(base, subfolders: bool, max_files: int = MAX_FILES,
                max_bytes: int = MAX_FILE_BYTES) -> Tuple[List[Path], List[Tuple[str, str]]]:
    """処理する画像の、入力のフォルダからの相対パスと、飛ばしたもの [(相対パス, 理由)] を返す。"""
    base = Path(base).resolve()
    files: List[Path] = []
    skipped: List[Tuple[str, str]] = []

    def visit(folder: Path, rel: Path, depth: int):
        for entry in sorted(os.scandir(folder), key=lambda e: natural_key(e.name)):
            name = entry.name
            r = rel / name
            if name.startswith("."):
                kind = "フォルダ" if entry.is_dir(follow_symlinks=False) else "ファイル"
                skipped.append((r.as_posix() + ("/" if kind == "フォルダ" else ""),
                                f"「.」で始まる名前（隠し{kind}）なので飛ばしました"))
                continue
            if entry.is_symlink():
                skipped.append((r.as_posix(), "リンクなので飛ばしました（フォルダの外を指すことがあるため）"))
                continue
            if entry.is_dir(follow_symlinks=False):
                if not subfolders:
                    continue
                if depth >= MAX_DEPTH:
                    skipped.append((r.as_posix() + "/", f"{MAX_DEPTH} 階層より深いので入りませんでした"))
                    continue
                visit(folder / name, r, depth + 1)
                continue
            if not entry.is_file(follow_symlinks=False):
                continue
            if Path(name).suffix.lower() not in IMAGE_EXTS:
                skipped.append((r.as_posix(), "対応していない拡張子です"))
                continue
            size = entry.stat(follow_symlinks=False).st_size
            if size == 0 or size > max_bytes:
                skipped.append((r.as_posix(), "中身が空か、大きすぎます"))
                continue
            if len(files) >= max_files:
                skipped.append((r.as_posix(), f"1回の上限（{max_files}ファイル）を超えたので飛ばしました"))
                continue
            files.append(r)

    visit(base, Path(), 0)
    return files, skipped


def out_parts(rel: Path) -> List[str]:
    """保存先に作るフォルダの名前（入力と同じ形。危ない文字は置きかえる）。"""
    return [safe_filename(p, default="folder") for p in rel.parent.parts]


def planned_size(width: int, height: int, steps) -> Tuple[int, int]:
    """手順を順にあてたときの、できあがりの大きさ。

    width・height は、写真の「向き」の情報どおりに回したあとの大きさを渡す
    （imageinfo.read_orientation と oriented_size。本番も、回してから手順をあてる）。
    """
    w, h = width, height
    for s in steps:
        if s["do"] == "resize":
            w, h = layout.fit_long_edge(w, h, s["long_edge"], s["allow_upscale"])
        elif s["do"] == "border":
            w, h = w + 2 * s["px"], h + 2 * s["px"]
    return w, h


def describe(steps) -> str:
    """手順を「縮める（長い辺 600）→ 枠（20px・#FFFFFF）」のような文にする。"""
    out = []
    for s in steps:
        label = STEP_NAMES[s["do"]]
        if s["do"] == "resize":
            label += f"（長い辺 {s['long_edge']}）"
        elif s["do"] == "adjust":
            label += f"（{adjust.PRESETS[s['kind']][1]} {s['strength']:+d}）"
        elif s["do"] == "border":
            label += f"（{s['px']}px・{s['color']}）"
        elif s["do"] == "flatten":
            label += f"（{s['color']}）"
        out.append(label)
    return " → ".join(out)
