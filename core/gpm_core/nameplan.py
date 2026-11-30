# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-45：画像の大きさや縦横からファイル名案の一覧を作る（内容は読まない・勝手に変えない。GIMP なしで動く）。

- フォルダ直下の PNG（20 件・1MB まで、リンクとサブフォルダは開かない）の幅と高さ・向き・明るさを測る
- 内容を AI で読んで名前を付けることはしない。元のファイルは一切変えず、案の CSV だけを作る
"""
from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import pngio
from . import safety
from . import selectai as S
from .ledger import report_csv

MAX_FILES = 20
MAX_BYTES = 1_000_000
MAX_PIXELS = 1_000_000
REPORT = "nameplan.csv"
NOTE = ("結果は目安です。このツールは画像の内容を AI で読んでいません。"
        "幅・高さ・向き・明るさから名前案の CSV を作っただけで、元のファイル名も中身も変えていません。"
        "最後は、自分の目で確かめてください")


class NamePlanError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_auto_rename() -> None:
    raise NamePlanError("画像の内容を AI で読んで勝手に名前を変えません。大きさからの案を CSV に出すだけです")


def naive_unsafe_name(raw_name: str) -> str:
    """失敗の見本：危険な文字や予約名を確かめずにそのまま返す。"""
    return raw_name


def _read_png_checked(path: Path) -> Tuple[int, int, int]:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        st = os.lstat(path)
    except OSError:
        raise NamePlanError(f"「{path.name}」を開けませんでした") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise NamePlanError("リンクではない、ふつうのファイルだけを使います")
    if st.st_size > MAX_BYTES:
        raise NamePlanError(f"「{path.name}」が大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    try:
        fd = os.open(path, flags)
    except OSError:
        raise NamePlanError("リンクではない、ふつうのファイルだけを使います") from None
    try:
        chunks: List[bytes] = []
        n = 0
        while True:
            buf = os.read(fd, 65536)
            if not buf:
                break
            n += len(buf)
            if n > MAX_BYTES:
                raise NamePlanError(f"「{path.name}」が大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
            chunks.append(buf)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    try:
        w, h, ch, rows = pngio.read(raw, max_pixels=MAX_PIXELS)
    except Exception:
        raise NamePlanError(f"「{path.name}」は読める PNG ではありません") from None
    # 平均の明るさ（1〜4 ch）
    total = cnt = 0
    for r in rows:
        for x in range(w):
            i = x * ch
            if ch >= 3:
                y = (r[i] * 3 + r[i + 1] * 6 + r[i + 2]) // 10
            else:
                y = r[i]
            total += y
            cnt += 1
    mean_y = total // max(1, cnt)
    return w, h, mean_y


def plan_folder(folder: str) -> List[Dict[str, str]]:
    p = Path(folder) if not isinstance(folder, Path) else folder
    try:
        st = os.lstat(p)
    except OSError:
        raise NamePlanError("探すフォルダは、リンクではない、ふつうのフォルダを選んでください") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise NamePlanError("探すフォルダは、リンクではない、ふつうのフォルダを選んでください")
    entries: List[Path] = []
    for child in sorted(p.iterdir(), key=lambda c: c.name):
        try:
            cst = os.lstat(child)
        except OSError:
            continue
        if stat.S_ISLNK(cst.st_mode) or not stat.S_ISREG(cst.st_mode):
            continue
        if child.suffix.lower() != ".png":
            continue
        entries.append(child)
    if not entries:
        raise NamePlanError("フォルダの直下に PNG が見つかりませんでした")
    if len(entries) > MAX_FILES:
        raise NamePlanError(f"ファイルが多すぎます（{MAX_FILES} 件まで）")
    used = {c.name.lower() for c in entries}
    rows: List[Dict[str, str]] = []
    for idx, child in enumerate(entries, 1):
        w, h, mean_y = _read_png_checked(child)
        aspect = "square" if w == h else ("wide" if w > h else "tall")
        tone = "light" if mean_y >= 170 else ("dark" if mean_y <= 85 else "mid")
        stem = safety.safe_filename(f"{idx:02d}_{aspect}_{w}x{h}_{tone}")
        cand = f"{stem}.png"
        n = 2
        while cand.lower() in used:
            cand = f"{stem}_{n}.png"
            n += 1
        used.add(cand.lower())
        rows.append({
            "old_name": child.name,
            "new_name": cand,
            "size": f"{w}×{h}",
            "aspect": aspect,
            "tone": tone,
        })
    return rows


def report_rows(rows: List[Dict[str, str]]) -> List[List[str]]:
    out = [["元の名前", "提案の名前案（変更していない）", "大きさ", "向き", "明るさ"]]
    for r in rows:
        out.append([r["old_name"], r["new_name"], r["size"], r["aspect"], r["tone"]])
    return out


def build_csv(rows: List[Dict[str, str]]) -> str:
    return report_csv(report_rows(rows))


def describe(rows: List[Dict[str, str]]) -> str:
    return f"{len(rows)} 件の PNG から名前案の一覧を作りました（元の名前は変えていない）"
