# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-4：3 つの OS 向け確認ワークフローの SHA 固定と安全検査を行う（GitHub 送信・push はしない。GIMP なしで動く）。"""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import Dict, List, Optional

from . import safety
from . import selectai as S

MAX_YAML_BYTES = 64_000
SHA_PIN_RE = re.compile(r"uses:\s*([A-Za-z0-9_.\-/]+)@([^\s#]+)")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
REQUIRED_OS = ("ubuntu-latest", "windows-latest", "macos-latest")
NOTE = ("結果は目安です。このツールは git push や GitHub Actions の起動を行いません。"
        "設定ファイルの SHA 固定と権限を点検し、見本メモを出しただけです")


class CiPlanError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_unpinned_uses(action_ref: str) -> str:
    """失敗の見本：@v4 のような変わるタグのままで外部アクションを固定しない。"""
    return f"uses: {action_ref}"


def refuse_remote_ci() -> None:
    raise CiPlanError("プラグインから git push や GitHub Actions の遠隔実行は行いません。設定の点検だけを行います")


def inspect_workflow(yaml_path) -> Dict[str, object]:
    if yaml_path is None or str(yaml_path).strip() == "":
        raise CiPlanError("点検するワークフロー YAML ファイルを選んでください")
    p = Path(yaml_path)
    if p.is_symlink() or not p.is_file():
        raise CiPlanError("ワークフロー YAML は、リンクではない、ふつうのファイルを選んでください")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise CiPlanError("リンクまたは開けないファイルは読みません") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_YAML_BYTES:
            raise CiPlanError(f"YAML が大きすぎます（{MAX_YAML_BYTES // 1000}KB まで）")
        raw = f.read(MAX_YAML_BYTES + 1)
    if len(raw) > MAX_YAML_BYTES:
        raise CiPlanError(f"YAML が大きすぎます（{MAX_YAML_BYTES // 1000}KB まで）")
    txt = raw.decode("utf-8")
    uses_hits = SHA_PIN_RE.findall(txt)
    unpinned = [f"{act}@{ref}" for act, ref in uses_hits if not HEX40_RE.match(ref)]
    if unpinned:
        raise CiPlanError(f"40桁 SHA で固定されていない uses があります: {', '.join(unpinned)}")
    if "contents: write" in txt or "write-all" in txt:
        raise CiPlanError("権限が広すぎます（permissions は contents: read にしてください）")
    if "pull_request_target" in txt:
        raise CiPlanError("pull_request_target の利用は避けてください")
    os_found = [os_name for os_name in REQUIRED_OS if os_name in txt]
    return {
        "file": safety.safe_filename(p.name, default="ci.yml"),
        "uses_count": len(uses_hits),
        "os_found": os_found,
        "read_only_perm": "contents: read" in txt,
        "python_utf8": "PYTHONUTF8" in txt,
    }


def build_report_text(info: Dict[str, object]) -> str:
    os_list = ", ".join(info["os_found"]) if info["os_found"] else "なし"
    lines = [
        f"点検対象: {info['file']}",
        f"SHA 固定済み uses: {info['uses_count']} 件（タグ指定 0 件）",
        f"確認対象 OS: {os_list}",
        f"最小権限 (contents: read): {'はい' if info['read_only_perm'] else '未確認'}",
        f"PYTHONUTF8 設定: {'はい' if info['python_utf8'] else 'なし'}",
        "注意: 実際の Windows / macOS 上の GIMP 動作確認は、各 OS の実機または CI 実行後にログで確認してください。",
    ]
    return "\n".join(lines) + "\n"


def describe(info: Dict[str, object]) -> List[str]:
    return [
        f"CI 点検：{info['file']}（SHA固定 {info['uses_count']} 件、OS {len(info['os_found'])} 種）",
        NOTE,
    ]
