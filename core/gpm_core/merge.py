# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""CSV の差し込み（データ駆動グラフィック）。GIMP なしで動く部分。

テンプレートの画像で、名前を「{列の名前}」にしたレイヤーが差し込む場所になる。
- 文字レイヤー：その列の文字に置き換える（文字はそのまま。マークアップとしては読まない）
- ふつうのレイヤー：その列に書いた画像（CSV と同じフォルダの中）を、レイヤーの枠に収めて置く

安全のための決まり
- CSV は 1MB・500 行・50 列・1 つの欄 500 文字まで。UTF-8（BOM ありも）か Shift_JIS（cp932）だけ
- 見えない制御の文字は断る（文字の欄の改行だけは使える）
- 画像の場所は、CSV のフォルダの中の相対パスだけ（「../」や絶対パスは断る。リンクも読まない）
- 書き出す名前は、ファイル名に使えない文字を「_」にし、同じ名前は「 (2)」にする
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .safety import safe_filename, safe_join
from .text import bad_char

MAX_BYTES = 1024 * 1024
MAX_ROWS = 500
MAX_COLUMNS = 50
MAX_CELL = 500
MIN_RATIO = 0.6
PLACEHOLDER_RE = re.compile(r"\{([^{}\s][^{}]{0,39})\}")


class MergeError(ValueError):
    pass


def decode_csv(raw: bytes) -> Tuple[str, str]:
    """UTF-8（先頭の BOM は外す）で読めなければ、Shift_JIS（cp932）で読む。どちらで読んだかも返す。"""
    if len(raw) > MAX_BYTES:
        raise MergeError(f"CSV が大きすぎます（上限 {MAX_BYTES // 1024}KB）")
    try:
        return raw.decode("utf-8-sig"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp932"), "Shift_JIS（cp932）"
    except UnicodeDecodeError:
        raise MergeError("CSV の文字を読めませんでした（UTF-8 か Shift_JIS で保存してください）") from None


def read_table(text: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """1 行目を列の名前にして読む。（列の名前, 行のリスト）を返す。"""
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as e:
        raise MergeError(f"CSV の書き方が違います（{e}）") from None
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise MergeError("CSV が空です")
    header = [h.strip() for h in rows[0]]
    if len(header) > MAX_COLUMNS:
        raise MergeError(f"列は {MAX_COLUMNS} 個までです")
    for h in header:
        if not h:
            raise MergeError("1 行目に、名前のない列があります")
        if bad_char(h) or len(h) > 40 or "{" in h or "}" in h:
            raise MergeError(f"列の名前「{h[:20]}」に使えない文字があるか、長すぎます")
    dup = sorted({h for h in header if header.count(h) > 1})
    if dup:
        raise MergeError(f"同じ名前の列があります：{'・'.join(dup)}")
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise MergeError(f"行は {MAX_ROWS} 行までです（いまは {len(body)} 行）")
    out = []
    for n, r in enumerate(body, 2):
        if len(r) > len(header):
            raise MergeError(f"{n} 行目の欄が、列の数より多いです")
        r = r + [""] * (len(header) - len(r))
        for h, c in zip(header, r):
            if len(c) > MAX_CELL:
                raise MergeError(f"{n} 行目の「{h}」が長すぎます（{MAX_CELL} 文字まで）")
            bad = bad_char(c, allow_newline=True)
            if bad:
                raise MergeError(f"{n} 行目の「{h}」に、見えない文字や制御文字（{bad}）が入っています")
        out.append(dict(zip(header, r)))
    return header, out


def read_table_naive(raw: bytes) -> Tuple[List[str], List[Dict[str, str]]]:
    """失敗の見本：UTF-8 で読み、BOM も列の名前の空白もそのまま（使わない）。"""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    return list(reader.fieldnames or []), list(reader)


def placeholder(layer_name: str) -> Optional[str]:
    m = PLACEHOLDER_RE.fullmatch((layer_name or "").strip())
    return m.group(1).strip() if m else None


def match_fields(header: Sequence[str], fields: Sequence[str]) -> Tuple[List[str], List[str]]:
    """（CSV にない差し込みの名前, 使われない列）。"""
    missing = [f for f in fields if f not in header]
    unused = [h for h in header if h not in fields]
    return missing, unused


def output_stem(row: Dict[str, str], column: str, index: int, digits: int = 3) -> str:
    """書き出す名前（拡張子なし）。列を選ばなければ行の番号。使えない文字は「_」。"""
    number = str(index).zfill(digits)
    if not column:
        return number
    value = (row.get(column) or "").strip()
    return safe_filename(value, default=number)[:80]


def output_naive(out_dir, row: Dict[str, str], column: str) -> Path:
    """失敗の見本：列の文字をそのままファイル名にする（同じ名前は上書き。使わない）。"""
    return Path(out_dir) / f"{row[column]}.png"


def fit_size(text: str, size: float, box_width: int, measure: Callable[[str, float], int],
             min_ratio: float = MIN_RATIO) -> Optional[float]:
    """1 行の文字が、枠の幅に収まる大きさ。最初の大きさから 5% ずつ下げ、min_ratio まで。収まらなければ None。"""
    if box_width <= 0:
        return None
    lines = text.split("\n") or [""]
    step = 0
    while True:
        s = round(size * (1 - 0.05 * step), 1)
        if s < size * min_ratio - 1e-9:
            return None
        if max(measure(line, s) for line in lines) <= box_width:
            return s
        step += 1


def image_path(csv_dir, value: str) -> Path:
    """CSV のフォルダの中の画像だけ。外を指す名前・リンクは断る。"""
    v = (value or "").strip()
    if not v:
        raise MergeError("画像の欄が空です")
    if Path(v).is_absolute() or "\\" in v or ":" in v:
        raise MergeError(f"画像は、CSV と同じフォルダの中の名前で書いてください（{v[:40]}）")
    base = Path(csv_dir)
    raw = base / v
    if raw.is_symlink():
        raise MergeError(f"画像のリンクは読みません（{v[:40]}）")
    try:
        p = safe_join(base, v)
    except ValueError:
        raise MergeError(f"画像が CSV のフォルダの外を指しています（{v[:40]}）") from None
    if not p.is_file():
        raise MergeError(f"画像が見つかりません（{v[:40]}）")
    return p


def contain(src_w: int, src_h: int, box_w: int, box_h: int) -> Tuple[int, int, int, int]:
    """枠に収まる大きさと、枠の中で真ん中に置くずれ（幅, 高さ, 横, 縦）。"""
    r = min(box_w / src_w, box_h / src_h)
    w, h = max(1, round(src_w * r)), max(1, round(src_h * r))
    return w, h, (box_w - w) // 2, (box_h - h) // 2


def describe(header: Sequence[str], rows: Sequence[Dict[str, str]], encoding: str, texts: Sequence[str],
             images: Sequence[str], name_column: str = "") -> List[str]:
    missing, unused = match_fields(header, list(texts) + list(images) + ([name_column] if name_column else []))
    lines = [f"CSV：{len(rows)} 行、列 {len(header)} 個（{encoding}）",
             f"差し込む文字：{'・'.join(texts) or 'なし'}／差し込む画像：{'・'.join(images) or 'なし'}"]
    lines.append(f"ファイル名：{'「' + name_column + '」の列' if name_column else '行の番号'}（同じ名前は「 (2)」）")
    if unused:
        lines.append(f"使わない列：{'・'.join(unused)}")
    if missing:
        lines.append(f"CSV にない列：{'・'.join(missing)}")
    return lines
