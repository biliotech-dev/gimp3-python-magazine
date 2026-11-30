# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-23：星と色の印を付ける（写真管理ソフトにはならない。GIMP なしで動く）。

- 評価は、画像そのものではなく、同じフォルダの CSV（ratings.csv）に書く
- 星は 0〜5、色は なし／赤／黄／緑／青／紫、選別は なし／採用／不採用
- 元の画像は開いて変えない。ネットの場所は開かない
"""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import export
from .ledger import report_csv
from .safety import chosen_base

MAX_FILES = 40
MAX_NAME = 80
REPORT = "ratings.csv"
STARS = tuple(range(6))
COLORS = ("なし", "赤", "黄", "緑", "青", "紫")
PICKS = ("なし", "採用", "不採用")

NOTE = ("結果は目安です。このツールは写真管理ソフトではありません。"
        "星と色と採用の印を、画像とは別の CSV に書いただけです。"
        "元の画像は変えていません。最後は、自分の目で確かめてください")


class RateFlagError(ValueError):
    pass


def refuse_catalog() -> None:
    raise RateFlagError("このツールは、写真管理ソフトにはなりません。星と色と採用の印を、別の表に書くだけです")


def naive_write_image(path: str, touched: List[str]) -> None:
    """失敗の見本：印を、画像ファイルの中へ書き込もうとする（実際には書かない）。"""
    touched.append(str(path))


def check_name(name: str) -> str:
    s = Path(str(name)).name
    if not s or s != str(name) or "/" in str(name) or "\\" in str(name) or s in (".", ".."):
        raise RateFlagError("ファイルの名前だけを書いてください（フォルダの位置は書けません）")
    if len(s) > MAX_NAME:
        raise RateFlagError(f"ファイルの名前が長すぎます（{MAX_NAME} 文字まで）")
    return s


def check_flag(star, color: str, pick: str) -> Tuple[int, str, str]:
    try:
        st = int(star)
    except (TypeError, ValueError):
        raise RateFlagError("星は 0〜5 の整数にしてください") from None
    if st not in STARS:
        raise RateFlagError("星は 0〜5 にしてください")
    if color not in COLORS:
        raise RateFlagError("色は、なし・赤・黄・緑・青・紫のどれかにしてください")
    if pick not in PICKS:
        raise RateFlagError("選別は、なし・採用・不採用のどれかにしてください")
    return st, color, pick


def check_dir(path) -> Path:
    if path is None or str(path).strip() == "":
        raise RateFlagError("保存先のフォルダを選んでください")
    if str(path).lower().startswith(("http://", "https://", "ftp://")):
        raise RateFlagError("このツールは、ネットの場所には書きません。手元のフォルダを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_dir():
        raise RateFlagError("保存先は、リンクではない、ふつうのフォルダを選んでください")
    return p


def parse_rows(text: str) -> List[Dict[str, str]]:
    if not text:
        return []
    # BOM
    if text.startswith("\ufeff"):
        text = text[1:]
    f = io.StringIO(text, newline="")
    r = csv.reader(f)
    rows = list(r)
    if not rows:
        return []
    head = [c.strip() for c in rows[0]]
    if head[:4] != ["ファイル", "星", "色", "選別"]:
        raise RateFlagError("表の先頭は「ファイル,星,色,選別」にしてください")
    if len(rows) - 1 > MAX_FILES:
        raise RateFlagError(f"行が多すぎます（{MAX_FILES} 件まで）")
    out: List[Dict[str, str]] = []
    for i, row in enumerate(rows[1:], 2):
        if not row or all(not str(c).strip() for c in row):
            continue
        while len(row) < 4:
            row.append("")
        name = check_name(row[0].strip())
        star, color, pick = check_flag(row[1].strip() or "0", row[2].strip() or "なし", row[3].strip() or "なし")
        out.append({"file": name, "star": str(star), "color": color, "pick": pick})
    return out


def upsert(rows: List[Dict[str, str]], name: str, star, color: str, pick: str) -> List[Dict[str, str]]:
    name = check_name(name)
    star, color, pick = check_flag(star, color, pick)
    item = {"file": name, "star": str(star), "color": color, "pick": pick}
    out = [r for r in rows if r["file"] != name]
    out.append(item)
    if len(out) > MAX_FILES:
        raise RateFlagError(f"件数が多すぎます（{MAX_FILES} 件まで）")
    out.sort(key=lambda r: r["file"])
    return out


def table(rows: List[Dict[str, str]]) -> str:
    body = [["ファイル", "星", "色", "選別"]]
    for r in rows:
        body.append([r["file"], r["star"], r["color"], r["pick"]])
    return report_csv(body)


def describe(rows: List[Dict[str, str]]) -> List[str]:
    n = len(rows)
    picks = sum(1 for r in rows if r["pick"] == "採用")
    return [f"印 {n} 件（採用 {picks} 件）。画像そのものには書いていません", NOTE]
