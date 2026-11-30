# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-3：3 つの OS と導入形態ごとの配置先・権限・SHA256 の計画を作る（OS や設定フォルダは書き換えない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Dict, List, Optional

from . import safety
from . import selectai as S

MAX_FILES = 20
MAX_FILE_BYTES = 1_000_000
TARGETS: Dict[str, Dict[str, str]] = {
    "linux-native": {
        "label": "Linux（標準パッケージ / AppImage）",
        "dest": "~/.config/GIMP/3.2/plug-ins/<plugin-name>/",
        "perm": "chmod +x <plugin-name>.py（追加の環境権限なし）",
    },
    "linux-flatpak": {
        "label": "Linux（Flatpak 版）",
        "dest": "~/.var/app/org.gimp.GIMP/config/GIMP/3.2/plug-ins/<plugin-name>/",
        "perm": "Flatpak 権限は増やさない（--filesystem=home は付けない）",
    },
    "linux-snap": {
        "label": "Linux（Snap 版）",
        "dest": "~/snap/gimp/current/.config/GIMP/3.2/plug-ins/<plugin-name>/",
        "perm": "strict 閉じ込めのまま（--classic を使わない）",
    },
    "windows-standard": {
        "label": "Windows（標準インストーラー）",
        "dest": "%APPDATA%\\GIMP\\3.2\\plug-ins\\<plugin-name>\\",
        "perm": "管理者権限（UAC 昇格）を要求しない",
    },
    "windows-msstore": {
        "label": "Windows（Microsoft Store 版・目安）",
        "dest": "%LOCALAPPDATA%\\Packages\\GIMP...\\LocalCache\\Roaming\\GIMP\\3.2\\plug-ins\\<plugin-name>\\",
        "perm": "ストアアプリのサンドボックス外へ書き込まない",
    },
    "macos": {
        "label": "macOS（公式 .dmg）",
        "dest": "~/Library/Application Support/GIMP/3.2/plug-ins/<plugin-name>/",
        "perm": "配布物には署名・公証を確認し、実行は利用者が確認",
    },
}
NOTE = ("結果は目安です。このツールは OS の設定フォルダや GIMP のプラグインフォルダを直接書き換えません。"
        "配置計画と SHA256 の控えを出しただけです。"
        "Windows・macOS・Flatpak/Snap の実際の配置パスは要実機確認です")


class PkgPlaceError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部インストーラーはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_broad_permission(kind: str) -> str:
    """失敗の見本：Flatpak や Snap にホーム全体や無制限の権限を要求しようとする。"""
    if "flatpak" in kind:
        return "flatpak override --user --filesystem=home org.gimp.GIMP"
    if "snap" in kind:
        return "snap install gimp --classic"
    return "sudo cp -r * /usr/lib/gimp/"


def refuse_system_install() -> None:
    raise PkgPlaceError("プラグインの中から OS の設定フォルダやシステム領域への自動コピー・権限変更は行いません。計画と SHA256 を出すだけです")


def inspect_plugin_dir(src_dir, target_kind: str) -> Dict[str, object]:
    if target_kind not in TARGETS:
        raise PkgPlaceError("配置先の種類が正しくありません")
    if src_dir is None or str(src_dir).strip() == "":
        raise PkgPlaceError("配置したいプラグインのフォルダを選んでください")
    p = Path(src_dir)
    if p.is_symlink() or not p.is_dir():
        raise PkgPlaceError("プラグインのフォルダは、リンクではない、ふつうのフォルダを選んでください")
    base = safety.chosen_base(p)
    plugin_name = safety.safe_filename(base.name, default="my-plugin")
    files = sorted((f for f in base.iterdir() if f.is_file() or f.is_symlink()), key=lambda f: f.name)
    if not files:
        raise PkgPlaceError("選んだフォルダの中にファイルがありません")
    if len(files) > MAX_FILES:
        raise PkgPlaceError(f"点検対象は {MAX_FILES} ファイルまでにしてください")
    hashes = []
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    for f in files:
        if f.is_symlink():
            raise PkgPlaceError(f"リンクのファイルは配置計画に含めません: {f.name}")
        try:
            fd = os.open(f, flags)
        except OSError as e:
            raise PkgPlaceError(f"開けないファイルです: {f.name}") from e
        with os.fdopen(fd, "rb") as fp:
            st = os.fstat(fp.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
                raise PkgPlaceError(f"サイズ上限または種類が合いません: {f.name}")
            raw = fp.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise PkgPlaceError(f"サイズ上限を超えています: {f.name}")
        safe_name = safety.safe_filename(f.name, default="file.py")
        safety.safe_join(base, safe_name)
        hashes.append((safe_name, len(raw), hashlib.sha256(raw).hexdigest()))
    info = TARGETS[target_kind]
    dest_preview = info["dest"].replace("<plugin-name>", plugin_name)
    return {
        "target_kind": target_kind,
        "label": info["label"],
        "plugin_name": plugin_name,
        "dest_preview": dest_preview,
        "perm": info["perm"],
        "hashes": hashes,
    }


def build_plan_text(plan: Dict[str, object]) -> str:
    lines = [
        f"プラグイン名: {plan['plugin_name']}",
        f"導入形態: {plan['label']}",
        f"配置先メモ（要実機確認）: {plan['dest_preview']}",
        f"権限方針（最小権限）: {plan['perm']}",
        "注意: 自動インストールや既存ファイルの自動入れ替えは行いません。",
        "",
        "SHA256:",
    ]
    for name, sz, digest in plan["hashes"]:
        lines.append(f"{digest}  {name} ({sz} byte)")
    return "\n".join(lines) + "\n"


def describe(plan: Dict[str, object]) -> List[str]:
    return [
        f"配置計画：{plan['label']} → {plan['dest_preview']}（{len(plan['hashes'])} 件）",
        NOTE,
    ]
