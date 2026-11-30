# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-50：選んだ同期用フォルダへ上書きせず書き出し、共有の注意を確かめる（クラウド API は使わない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict, List, Optional

from . import ledger, safety, text
from . import selectai as S

NOTE = ("結果は目安です。このツールは Google Drive や Dropbox の API を使いません。"
        "自動の公開共有も上書きもしません。同期フォルダへ出したファイルは同期アプリ経由で他者に見えることがあるため、"
        "書き出す前に中身と個人情報を自分の目で確かめてください")


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや有料 API、外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


class SyncBoxError(ValueError):
    pass


def refuse_cloud_api(path: Optional[str] = None) -> None:
    """Google Drive / Dropbox API や自動共有リンク作成は行わない。"""
    S.refuse_real_model(path)
    raise SyncBoxError("クラウド各社の API 呼び出しや、自動の公開共有は行いません。手元のフォルダを選んでください")


def naive_overwrite_name(base_dir: Path, filename: str) -> Path:
    """失敗の見本：既存のファイルがあっても、そのまま同じ名前で上書きしようとする。"""
    return Path(base_dir) / filename


def check_dest_dir(folder) -> Path:
    """選んだ同期用フォルダそのものがリンクでなく、実在するフォルダであることを確かめる。"""
    if folder is None or str(folder).strip() == "":
        raise SyncBoxError("書き出し先のフォルダを選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise SyncBoxError("書き出し先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def plan_export_path(folder, raw_stem: str) -> Path:
    """安全なファイル名を作り、リンクをたどらず上書きもしない書き出し先パスを返す。"""
    base = check_dest_dir(folder)
    stem = text.check_user_text("ファイル名", raw_stem, 40)
    safe = safety.safe_filename(stem, default="export")
    if not safe.lower().endswith(".png"):
        safe += ".png"
    target = safety.child_no_link(base, safe)
    return safety.no_overwrite_path(target)


def manifest_rows(dest_path: Path, data: bytes) -> List[List[str]]:
    digest = hashlib.sha256(data).hexdigest()[:16]
    return [
        ["ファイル", "大きさ(bytes)", "SHA256(先頭16)", "共有の注意"],
        [
            ledger.cell_safe(dest_path.name),
            str(len(data)),
            digest,
            "同期・共有がオンのフォルダでは他者に見えることがあります（メタデータなし）",
        ],
    ]


def describe(dest_path: Path) -> List[str]:
    return [
        f"書き出し予定：{dest_path.name}（上書きなし・クラウド API は使わない）",
        NOTE,
    ]
