# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-51：Git 用の控え PNG と LFS 設定例を手元に出す（git コマンドは実行しない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import List, Optional

from . import ledger, safety, text
from . import selectai as S

MAX_BYTES = 4_000_000
MAX_PIXELS = 1_000_000
LFS_SAMPLE = (
    "# Git LFS 設定の例（使うときは自分で .gitattributes へ見直して入れる）\n"
    "*.xcf filter=lfs diff=lfs merge=lfs -text\n"
    "*.png filter=lfs diff=lfs merge=lfs -text\n"
)
NOTE = ("結果は目安です。このツールは git add・commit・push を実行しません。"
        "控えの PNG と .gitattributes の見本を手元に出しただけです。"
        "既存の .gitattributes は書き換えません。最後は、自分の目で確かめてください")


class GitPrepError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部コマンド呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_git_exec() -> None:
    raise GitPrepError("git add・commit・push は自動では実行しません。控えの PNG と設定例を出すだけです")


def naive_overwrite_gitattr(folder: Path) -> Path:
    """失敗の見本：既存の .gitattributes を確かめずに直接上書きしようとする。"""
    return Path(folder) / ".gitattributes"


def check_dest_dir(folder) -> Path:
    if folder is None or str(folder).strip() == "":
        raise GitPrepError("書き出し先のフォルダを選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise GitPrepError("書き出し先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def safe_stem(raw_stem: str) -> str:
    s = text.check_user_text("ファイル名", raw_stem, 40)
    return safety.safe_filename(s, default="preview")


def summary_rows(png_name: str, png_bytes: bytes, w: int, h: int) -> List[List[str]]:
    digest = hashlib.sha256(png_bytes).hexdigest()[:16]
    return [
        ["控えPNG", "大きさ", "SHA256(先頭16)", "Git設定例"],
        [ledger.cell_safe(png_name), f"{w}×{h}", digest, "gitattributes.sample（別ファイル）"],
    ]


def describe(stem: str, w: int, h: int) -> List[str]:
    return [
        f"{stem}_preview.png（{w}×{h}）と LFS 設定例を出す準備をしました（git は実行しない）",
        NOTE,
    ]
