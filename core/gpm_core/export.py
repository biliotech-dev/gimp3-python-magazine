# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""書き出しの準備（core.export のうち、GIMP がなくても動く部分）。

- 入力のフォルダから、処理してよい画像だけを選ぶ（T01・T03・T04）
- 保存先の名前を、安全に・上書きせずに決める（T04・T05）
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import List, Tuple

from .safety import UnsafePathError, no_overwrite_path, safe_filename, safe_join

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
FORMAT_EXT = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "pdf": ".pdf"}
MAX_FILE_BYTES = 200 * 1024 * 1024      # 1ファイル 200MB まで
MAX_FILES = 500                         # 1回に 500 ファイルまで


_NUM = re.compile(r"([0-9\uff10-\uff19]+)")      # 半角と全角の数字だけ（「²」や、ほかの国の数字は文字として並べる）


def _num(t: str):
    """数字の並びを (けた数, 数字) にする。int にしないので、とても長い数字でも落ちない。先頭の 0 は数えない。"""
    d = "".join(str(unicodedata.decimal(c, 0)) for c in t).lstrip("0") or "0"
    return (len(d), d)


def natural_key(name: str):
    """「img2」が「img10」より前に来る並べ方。数字は半角・全角だけを数として見る（「1²2.png」でも落ちない）。"""
    return [_num(t) if i % 2 else t.lower() for i, t in enumerate(_NUM.split(name))]


def check_folders(in_dir, out_dir) -> Tuple[Path, Path]:
    """入力と保存先のフォルダを確かめる。同じフォルダは不可（元のファイルを守るため）。"""
    if in_dir is None or out_dir is None:
        raise ValueError("入力のフォルダと保存先のフォルダを、両方選んでください")
    src = Path(in_dir).resolve()
    dst = Path(out_dir).resolve()
    if not src.is_dir():
        raise ValueError(f"入力のフォルダが見つかりません: {src}")
    if not dst.is_dir():
        raise ValueError(f"保存先のフォルダが見つかりません: {dst}")
    if src == dst:
        raise ValueError("入力と保存先は、別のフォルダにしてください（元の画像を守るため）")
    return src, dst


def list_images(folder, max_files: int = MAX_FILES,
                max_bytes: int = MAX_FILE_BYTES) -> Tuple[List[Path], List[Tuple[str, str]]]:
    """フォルダの直下から、処理してよい画像を選ぶ。

    戻り値：（処理するファイルの一覧, [(名前, 飛ばした理由)]）
    - サブフォルダには入らない
    - シンボリックリンク・隠しファイル・対応していない拡張子・大きすぎるファイルは飛ばす
    """
    base = Path(folder).resolve()
    files: List[Path] = []
    skipped: List[Tuple[str, str]] = []
    for entry in sorted(os.scandir(base), key=lambda e: natural_key(e.name)):
        name = entry.name
        if name.startswith("."):
            continue                        # 隠しファイルは数にも入れない
        if entry.is_symlink():
            skipped.append((name, "リンクなので飛ばしました（フォルダの外を指すことがあるため）"))
            continue
        if not entry.is_file(follow_symlinks=False):
            continue
        if Path(name).suffix.lower() not in IMAGE_EXTS:
            skipped.append((name, "対応していない拡張子です"))
            continue
        size = entry.stat(follow_symlinks=False).st_size
        if size > max_bytes:
            skipped.append((name, f"ファイルが大きすぎます（上限 {max_bytes // (1024 * 1024)}MB）"))
            continue
        if size == 0:
            skipped.append((name, "中身が空です"))
            continue
        if len(files) >= max_files:
            skipped.append((name, f"1回の上限（{max_files}ファイル）を超えたので飛ばしました"))
            continue
        files.append(base / name)
    return files, skipped


def output_name(src: Path, fmt: str, suffix: str = "") -> str:
    """元の名前から、保存するファイルの名前を作る（形式に合わせて拡張子を変える）。"""
    if fmt not in FORMAT_EXT:
        raise ValueError(f"対応していない形式です: {fmt}")
    stem = safe_filename(Path(src).stem + suffix, default="image")
    return stem[:140] + FORMAT_EXT[fmt]


def reserve_output(out_dir, name: str) -> Path:
    """保存先のファイル名を「予約」する。

    - 保存先のフォルダの外には出さない（safe_join）
    - 同じ名前があれば「名前 (2).jpg」にする
    - 空のファイルを排他的に作って、ほかの処理との取り合いでも上書きしない
    失敗したら、呼んだ側で release_output() を呼んで空のファイルを消す。
    """
    target = safe_join(out_dir, safe_filename(name))
    if target.parent != Path(out_dir).resolve():
        raise UnsafePathError("保存先のフォルダの直下にだけ保存します")
    for _ in range(100):
        candidate = no_overwrite_path(target)
        try:
            with open(candidate, "xb"):
                pass
            return candidate
        except FileExistsError:
            continue
    raise FileExistsError(f"保存先の名前を決められませんでした: {target}")


def release_output(path: Path) -> None:
    """予約したまま使わなかった空のファイルを消す（中身があるファイルは消さない）。"""
    try:
        p = Path(path)
        if p.is_file() and p.stat().st_size == 0:
            p.unlink()
    except OSError:
        pass


# ---- ステップ1-6：クイック書き出しの保存先 ---------------------------------

QUICK_FOLDER = "gpm-export"


def quick_folder(src_file) -> Path:
    """元のファイルと同じ場所に「gpm-export」フォルダを用意して返す。

    - 元のファイルがない（まだ保存していない）画像は断る
    - gpm-export がリンクやファイルなら断る（別の場所へ書かされるのを防ぐ。T04）
    """
    if src_file is None:
        raise ValueError("まだ保存していない画像です。先に保存するか、保存先を選べる「クイック書き出し（設定）」を使ってください")
    parent = Path(src_file).parent
    if not parent.is_dir():
        raise ValueError("元のファイルのフォルダが見つかりません")
    target = parent / QUICK_FOLDER
    if target.is_symlink():
        raise UnsafePathError(f"{QUICK_FOLDER} がリンクになっているので、使いません")
    if target.exists() and not target.is_dir():
        raise UnsafePathError(f"{QUICK_FOLDER} という名前のファイルがあるので、使いません")
    target.mkdir(exist_ok=True)
    return target.resolve()


def check_out_dir(out_dir) -> Path:
    """保存先のフォルダを確かめる（リンクは不可）。"""
    if out_dir is None:
        raise ValueError("保存先のフォルダを選んでください")
    out_dir = Path(out_dir)
    if out_dir.is_symlink() or not out_dir.is_dir():
        raise ValueError(f"保存先のフォルダがありません（リンクは使えません）: {out_dir.name}")
    return out_dir.resolve()


# ---- ステップ1-8：レイヤーの名前からファイル名を作る -----------------------

MAX_LAYERS = 500          # 1回に書き出すレイヤーは500枚まで
MAX_LAYER_NAME = 80


def layer_file_stems(labels, numbered: bool = True) -> List[str]:
    """レイヤーの名前（信用しない入力）から、重ならないファイル名（拡張子なし）を作る。

    - ../ や / や制御文字・Windows の予約名は safe_filename で直す（T04）
    - 大文字と小文字だけが違う名前は、同じ名前とみなして番号をつける。
      Windows と macOS の多くの設定では、Logo.png と logo.png は同じファイルになるため（T05）
    - numbered なら、上から順の番号を先頭につける（並び順が分かる）
    """
    labels = list(labels)
    if len(labels) > MAX_LAYERS:
        raise ValueError(f"レイヤーは {MAX_LAYERS} 枚までです（{len(labels)} 枚あります）")
    width = max(2, len(str(len(labels))))
    stems, used = [], set()
    for i, label in enumerate(labels, start=1):
        base = safe_filename(str(label), default="layer")[:MAX_LAYER_NAME]
        if numbered:
            base = f"{i:0{width}d}-{base}"
        stem, n = base, 2
        while stem.casefold() in used:
            stem = f"{base}_{n}"
            n += 1
        used.add(stem.casefold())
        stems.append(stem)
    return stems
