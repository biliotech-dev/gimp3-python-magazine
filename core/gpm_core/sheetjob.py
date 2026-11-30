# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-48：書き出した CSV の行から見本画像を並べ、結果の CSV を別に書く（スプレッドシート API は使わない。GIMP なしで動く）。"""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
from typing import Dict, List, Optional

from . import ledger, safety, text
from . import selectai as S

MAX_BYTES = 65_536
MAX_ROWS = 20
NOTE = ("結果は目安です。このツールは Google スプレッドシートの API や OAuth を使いません。"
        "手元へ書き出した CSV を読み、新しい見本画像と別の結果 CSV を出しただけです。"
        "元の CSV は書き換えていません。最後は、自分の目で確かめてください")


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや有料 API、外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


class SheetJobError(ValueError):
    pass


def refuse_sheets_api(path: Optional[str] = None) -> None:
    """Google スプレッドシート API（gspread 等）・OAuth・キー読み取りは行わない。"""
    S.refuse_real_model(path)
    raise SheetJobError("Google スプレッドシートの API（gspread 等）や OAuth は使いません。手元の CSV を選んでください")


def naive_write_back(in_path: Path) -> Path:
    """失敗の見本：入力した元の CSV へ、そのまま上書きして書き戻す。"""
    return Path(in_path)


def _read_csv_nofollow(path) -> str:
    if path is None or str(path).strip() == "":
        raise SheetJobError("読み込む CSV ファイルを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise SheetJobError("CSV ファイルは、リンクではない、ふつうのファイルを選んでください")
    if p.suffix.lower() != ".csv":
        raise SheetJobError("拡張子が .csv のファイルを選んでください")
    fd = None
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
        st = os.fstat(fd)
        if st.st_size > MAX_BYTES:
            raise SheetJobError(f"CSV が大きすぎます（{MAX_BYTES // 1024}KB まで）")
        raw = os.read(fd, MAX_BYTES + 1)
    except OSError as e:
        if getattr(e, "errno", None) == 40:
            raise SheetJobError("リンクの CSV ファイルは開きません") from e
        raise SheetJobError("CSV ファイルを読めません") from e
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > MAX_BYTES:
        raise SheetJobError(f"CSV が大きすぎます（{MAX_BYTES // 1024}KB まで）")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise SheetJobError("CSV は UTF-8 にしてください") from e


def load_rows(path) -> List[Dict[str, str]]:
    """CSV から title/color（または 題名/色）の行を読む。制御文字・不正色は断る。"""
    body = _read_csv_nofollow(path)
    reader = csv.DictReader(io.StringIO(body))
    if not reader.fieldnames:
        raise SheetJobError("CSV の 1 行目に見出しがありません")
    fields = [f.strip() for f in reader.fieldnames]
    t_col = "title" if "title" in fields else ("題名" if "題名" in fields else None)
    c_col = "color" if "color" in fields else ("色" if "色" in fields else None)
    if not t_col or not c_col:
        raise SheetJobError("見出しに title と color（または 題名 と 色）が必要です")
    items: List[Dict[str, str]] = []
    for idx, row in enumerate(reader, 2):
        if len(items) >= MAX_ROWS:
            raise SheetJobError(f"行が多すぎます（{MAX_ROWS} 行まで）")
        raw_title = (row.get(t_col) or "").strip()
        raw_color = (row.get(c_col) or "").strip()
        if not raw_title and not raw_color:
            continue
        title = text.check_user_text(f"{idx} 行目の題名", raw_title, 40)
        color = text.check_color(raw_color)
        out_name = safety.safe_filename(f"{len(items) + 1:02d}_{title}.png", default=f"row_{len(items) + 1:02d}.png")
        if not out_name.lower().endswith(".png"):
            out_name += ".png"
        items.append({"row": str(idx), "title": title, "color": color, "file": out_name})
    if not items:
        raise SheetJobError("データ行が空です")
    return items


def result_csv_rows(items: List[Dict[str, str]]) -> List[List[str]]:
    out = [["元の行", "題名", "色", "予定ファイル名", "状態"]]
    for it in items:
        out.append([
            ledger.cell_safe(it["row"]),
            ledger.cell_safe(it["title"]),
            ledger.cell_safe(it["color"]),
            ledger.cell_safe(it["file"]),
            "書き出し済み（元の CSV は未変更）",
        ])
    return out


def describe(items: List[Dict[str, str]]) -> List[str]:
    return [
        f"CSV の {len(items)} 行を読み、見本と結果 CSV を作る準備をしました（API は使わない）",
        NOTE,
    ]
