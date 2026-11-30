# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-26：フォントのライセンス確認メモ（GIMP なしで動く部分）。

- 画像の文字レイヤーで使っているフォントを一覧にし、ライセンスを「自分で書く」欄をつけた CSV を作る
- ライセンスは判定しない。fsType（埋め込みの印）も、ライセンスの欄の言葉も「手がかり」として写すだけ
- フォントのファイルは、GIMP のフォントの名前と、ファイルの中の「名前の表」で結びつける（ファイル名では結ばない）
- 前のメモを読んで、自分で書いた欄を引きつぐ。前のメモは信用しない入力として、大きさ・行数・見出しを確かめる。
  表計算ソフトで Shift_JIS（cp932）で保存し直したメモも読む。書くときにつけた「'」は、読むときに 1 つだけ外す
- 新しいメモは、新しい名前で書く（上書きしない）
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import fontinfo
from .report import safe_cell

MAX_FONT_FILES = 200
MAX_MEMO_BYTES = 1024 * 1024
MAX_MEMO_ROWS = 500
MAX_CELL = 2000
MAX_LAYERS_LISTED = 5
SAMPLE_LEN = 12
HEADER = ("フォント", "使っているレイヤー", "文字の見本", "見つかったファイル", "著作権の欄",
          "ライセンスの欄の手がかり", "ライセンスの URL（欄にあったもの。開いていない）", "埋め込みの印（fsType）",
          "ライセンスの種類（自分で書く）", "確かめた文書・URL（自分で書く）", "確かめた日（自分で書く）",
          "使ってよい用途（自分で書く）", "メモ（自分で書く）")
MANUAL = HEADER[8:]
DISCLAIMER = ("このメモはライセンスを判定しません。fsType やライセンスの欄は手がかりです。"
              "配布元のライセンスの文書を読んで、「自分で書く」欄を埋めてください")


class MemoError(ValueError):
    pass


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", name or "")).strip().casefold()


def face_keys(face) -> List[str]:
    n, j = face.names, face.names_ja
    keys = [n.get("full_name", ""), f"{n.get('family', '')} {n.get('subfamily', '')}",
            f"{n.get('typo_family', '')} {n.get('subfamily', '')}", j.get("full_name", "")]
    return [k for k in dict.fromkeys(norm(x) for x in keys) if k]


def scan_fonts(folder) -> Tuple[Dict[str, Tuple[str, object]], List[str]]:
    """フォルダの直下のフォントを読み、名前 → (ファイル名, 中の 1 つ) にする。下のフォルダとリンクは読まない。"""
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir():
        raise MemoError(f"フォントのフォルダがありません（リンクは使えません）: {folder.name}")
    index: Dict[str, Tuple[str, object]] = {}
    problems: List[str] = []
    files = sorted(p for p in folder.iterdir()
                   if p.suffix.lower() in fontinfo.FONT_EXTS and p.is_file() and not p.is_symlink())
    if len(files) > MAX_FONT_FILES:
        problems.append(f"フォントのファイルが {MAX_FONT_FILES} を超えています。はじめの {MAX_FONT_FILES} 個だけ読みました")
        files = files[:MAX_FONT_FILES]
    for p in files:
        try:
            faces = fontinfo.read_font_file(p)
        except (fontinfo.FontInfoError, OSError) as e:
            problems.append(f"{p.name}：{e if isinstance(e, fontinfo.FontInfoError) else '読めませんでした'}")
            continue
        for face in faces:
            for k in face_keys(face):
                index.setdefault(k, (p.name, face))
    return index, problems


def match_naive(font_name: str, folder) -> Optional[str]:
    """失敗の見本：ファイル名で探す（使わない）。"""
    want = re.sub(r"[\s_-]", "", font_name).casefold()
    for p in Path(folder).iterdir():
        if re.sub(r"[\s_-]", "", p.stem).casefold() == want:
            return p.name
    return None


def judge_naive(face) -> str:
    """失敗の見本：fsType が 0 なら「使える」とする（使わない。fsType はライセンスではない）。"""
    return "使える" if face.fs_type == 0 else "使えない"


def collect(layers: Sequence[Tuple[str, str, Sequence[str], str, bool]]) -> Dict[str, Dict]:
    """(レイヤーの名前, レイヤーのフォント, マークアップの中のフォント, 文字, 見えるか) から、フォントごとにまとめる。"""
    out: Dict[str, Dict] = {}
    for name, base, extra, text, visible in layers:
        label = name if visible else f"{name}（見えない）"
        for f in [base, *extra]:
            if not f:
                continue
            d = out.setdefault(f, {"layers": [], "sample": ""})
            if label not in d["layers"]:
                d["layers"].append(label)
            if not d["sample"] and text:
                s = text.replace("\n", " ")
                d["sample"] = s if len(s) <= SAMPLE_LEN else s[:SAMPLE_LEN] + "…"
    return out


def layers_text(names: List[str]) -> str:
    head = "・".join(names[:MAX_LAYERS_LISTED])
    return head + (f" ほか {len(names) - MAX_LAYERS_LISTED} 枚" if len(names) > MAX_LAYERS_LISTED else "")


def unescape_cell(s: str) -> str:
    """safe_cell がつけた「'」を 1 つだけ外す。ほかの ' はそのまま。"""
    if s.startswith("'") and safe_cell(s[1:]) == s:
        return s[1:]
    return s


def read_previous_text(text: str) -> Dict[str, List[str]]:
    """前のメモから、フォント → 自分で書いた欄。見出しが違えば断る。"""
    if len(text.encode("utf-8")) > MAX_MEMO_BYTES:
        raise MemoError(f"前のメモが大きすぎます（上限 {MAX_MEMO_BYTES // 1024}KB）")
    text = text.lstrip("\ufeff")
    rows = []
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        for i, row in enumerate(reader):
            if i > MAX_MEMO_ROWS:
                raise MemoError(f"前のメモの行が多すぎます（上限 {MAX_MEMO_ROWS} 行）")
            if any(len(c) > MAX_CELL for c in row):
                raise MemoError(f"前のメモに、長すぎるセルがあります（上限 {MAX_CELL} 文字）")
            rows.append(row)
    except csv.Error:
        raise MemoError("前のメモを CSV として読めませんでした") from None
    if not rows or tuple(rows[0]) != HEADER:
        raise MemoError("前のメモの見出しが、このツールのメモと違います")
    out: Dict[str, List[str]] = {}
    for row in rows[1:]:
        if len(row) != len(HEADER):
            raise MemoError("前のメモに、列の数が違う行があります")
        font = unescape_cell(row[0])
        vals = [unescape_cell(c) for c in row[8:]]
        if any(v.strip() for v in vals):
            out[font] = vals
    return out


def decode_memo(raw: bytes) -> Tuple[str, str]:
    """前のメモの文字を読む。UTF-8 で読めなければ、Shift_JIS（cp932）で読む。どちらで読んだかも返す。"""
    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp932"), "Shift_JIS（cp932）"
    except UnicodeDecodeError:
        raise MemoError("前のメモの文字を読めませんでした（UTF-8 か Shift_JIS の CSV にしてください）") from None


def read_previous_naive(path) -> Dict[str, List[str]]:
    """失敗の見本：UTF-8 だけで読む（使わない）。"""
    return read_previous_text(Path(path).read_bytes().decode("utf-8"))


def read_previous_file(path) -> Tuple[Dict[str, List[str]], str]:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise MemoError("前のメモが見つかりません（リンクは読みません）")
    if p.stat().st_size > MAX_MEMO_BYTES:
        raise MemoError(f"前のメモが大きすぎます（上限 {MAX_MEMO_BYTES // 1024}KB）")
    text, enc = decode_memo(p.read_bytes())
    return read_previous_text(text), enc


def make_rows(usage: Dict[str, Dict], index: Optional[Dict], prev: Dict[str, List[str]]) -> List[List[str]]:
    rows = []
    for font in sorted(usage, key=norm):
        u = usage[font]
        hit = index.get(norm(font)) if index is not None else None
        if hit:
            fname, face = hit
            info = [f"{fname}（中の {face.index + 1} 番目）", face.names.get("copyright", ""),
                    fontinfo.license_hint(face), face.names.get("license_url", ""), fontinfo.fs_type_text(face.fs_type)]
        else:
            info = ["（見つからず）" if index is not None else "（フォントのフォルダを選んでいない）", "", "", "", ""]
        rows.append([font, layers_text(u["layers"]), u["sample"], *info, *prev.get(font, [""] * len(MANUAL))])
    return rows


def memo_name(stem: str) -> str:
    return f"{stem}-font-license.csv"
