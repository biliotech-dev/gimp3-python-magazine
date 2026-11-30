# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-9：プラグインのフォルダから、拡張機能パッケージ（.gex）の下書きを作る（GIMP へ自動では入れない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import io
import os
import re
import stat
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence
from xml.sax.saxutils import escape

from . import packkit, safety, text
from . import selectai as S

MAX_FILES = 60
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 8_000_000
SKIP_DIRS = ("__pycache__",)
SKIP_EXTS = (".pyc", ".pyo")
BLOCKED_EXTS = (".exe", ".dll", ".so", ".dylib", ".bat", ".cmd", ".ps1", ".sh")
ID_RE = re.compile(r"^[a-z][a-z0-9]*(\.[a-z0-9][a-z0-9-]*){2,5}$")
VER_RE = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
DATE_RE = re.compile(r"^20\d\d-\d\d-\d\d$")
LICENSES = ("MIT", "GPL-3.0-or-later", "CC0-1.0", "Apache-2.0", "BSD-3-Clause")
NOTE = ("結果は目安です。このツールは .gex の下書きと SHA256 の控えを作るだけで、GIMP の拡張機能のフォルダへ自動では入れません。"
        "GIMP 3.2.8 で .gex のプラグインが動くかは要実機確認です")


class GexPackError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_metainfo(ext_id: str, name: str) -> str:
    """失敗の見本：名前をそのまま XML に差しこむ（< や & で形がくずれ、別の項目を足されるおそれ）。"""
    return f"<component type=\"addon\"><id>{ext_id}</id><name>{name}</name></component>"


def refuse_auto_install() -> None:
    raise GexPackError("GIMP の拡張機能のフォルダへ自動でコピーしたり、有効にしたりはしません。.gex と SHA256 の控えを作るだけです")


def check_fields(ext_id: str, name: str, summary: str, version: str, date: str, license_name: str) -> Dict[str, str]:
    if not ID_RE.match(ext_id or ""):
        raise GexPackError("拡張機能の ID は、org.example.my-plugin のような逆ドメインの形（小文字）で入れてください")
    text.check_user_text("名前", name, 60)
    text.check_user_text("ひとこと説明", summary, 120)
    if not VER_RE.match(version or ""):
        raise GexPackError("版は 1.0.0 の形で入れてください")
    if not DATE_RE.match(date or ""):
        raise GexPackError("日付は 2026-11-25 の形で入れてください")
    if license_name not in LICENSES:
        raise GexPackError("ライセンスは " + "・".join(LICENSES) + " から選んでください")
    return {"id": ext_id, "name": name, "summary": summary, "version": version, "date": date, "license": license_name}


def build_metainfo(meta: Dict[str, str], entry: str) -> str:
    """AppStream の addon 形式。文字は escape してから入れる。"""
    e = {k: escape(v) for k, v in meta.items()}
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<component type="addon">',
        f"  <id>{e['id']}</id>",
        "  <extends>org.gimp.GIMP</extends>",
        f"  <name>{e['name']}</name>",
        f"  <summary>{e['summary']}</summary>",
        "  <metadata_license>CC0-1.0</metadata_license>",
        f"  <project_license>{e['license']}</project_license>",
        "  <releases>",
        f"    <release version=\"{e['version']}\" date=\"{e['date']}\"/>",
        "  </releases>",
        "  <requires>",
        '    <id version="3.2.0" compare="ge">org.gimp.GIMP</id>',
        "  </requires>",
        "  <custom>",
        f"    <value key=\"GIMP::plug-in-path\">{escape(entry)}</value>",
        "  </custom>",
        "</component>",
        "",
    ])


def _read_nofollow(f: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(f, flags)
    except OSError as e:
        raise GexPackError(f"リンクまたは開けないファイルは入れません: {f.name}") from e
    with os.fdopen(fd, "rb") as fp:
        st = os.fstat(fp.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
            raise GexPackError(f"大きすぎるか、ふつうのファイルではありません: {f.name}")
        raw = fp.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise GexPackError(f"大きすぎるファイルです: {f.name}")
    return raw


def collect_plugin(plugin_dir) -> Dict[str, object]:
    """プラグインのフォルダを、リンクを開かずに読む。キャッシュは外し、実行ファイルは断る。"""
    if plugin_dir is None or str(plugin_dir).strip() == "":
        raise GexPackError("まとめるプラグインのフォルダを選んでください")
    p = Path(plugin_dir)
    if p.is_symlink() or not p.is_dir():
        raise GexPackError("プラグインのフォルダは、リンクではない、ふつうのフォルダを選んでください")
    base = safety.chosen_base(p)
    plug = base.name
    if safety.safe_filename(plug, default="") != plug:
        raise GexPackError("プラグインのフォルダ名に使えない文字があります")
    if not (base / f"{plug}.py").is_file() or (base / f"{plug}.py").is_symlink():
        raise GexPackError(f"フォルダと同じ名前の本体（{plug}.py）が見つかりません")
    files, skipped, total = [], 0, 0
    for root, dnames, fnames in os.walk(base, followlinks=False):
        rootp = Path(root)
        for d in list(dnames):
            if (rootp / d).is_symlink():
                raise GexPackError(f"リンクのフォルダは入れません: {d}")
            if d in SKIP_DIRS:
                dnames.remove(d)
                skipped += 1
        dnames.sort()
        for fn in sorted(fnames):
            f = rootp / fn
            if f.suffix.lower() in SKIP_EXTS:
                skipped += 1
                continue
            if f.suffix.lower() in BLOCKED_EXTS:
                raise GexPackError(f"実行ファイルやスクリプトの起動ファイルは入れません: {fn}")
            if f.is_symlink():
                raise GexPackError(f"リンクのファイルは入れません: {fn}")
            rel = f.relative_to(base).as_posix()
            raw = _read_nofollow(f)
            total += len(raw)
            files.append((rel, raw))
            if len(files) > MAX_FILES:
                raise GexPackError(f"ファイルは {MAX_FILES} 件までにしてください")
            if total > MAX_TOTAL_BYTES:
                raise GexPackError(f"合計の大きさは {MAX_TOTAL_BYTES // 1_000_000}MB までにしてください")
    return {"plugin": plug, "files": files, "skipped": skipped}


def build_gex_bytes(meta: Dict[str, str], col: Dict[str, object]) -> Dict[str, object]:
    ext_id = meta["id"]
    plug = col["plugin"]
    # 公式の goat-exercises に合わせ、プラグインは ID フォルダの直下に置く。入口はファイル名（複数ならコロン区切り）。
    entry = f"{plug}.py"
    members = [(f"{ext_id}/{ext_id}.metainfo.xml", build_metainfo(meta, entry).encode("utf-8"), 0o644)]
    for rel, raw in col["files"]:
        mode = 0o755 if rel == f"{plug}.py" else 0o644
        members.append((f"{ext_id}/{rel}", raw, mode))
    buf = io.BytesIO()
    sums = []
    probe = Path("/gex-probe")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, raw, mode in members:
            packkit.check_zip_member(probe, name)
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.external_attr = (stat.S_IFREG | mode) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, raw)
            sums.append((hashlib.sha256(raw).hexdigest(), name))
    data = buf.getvalue()
    return {"data": data, "sha256": hashlib.sha256(data).hexdigest(), "members": sums, "entry": entry}


def build_sums_text(file_name: str, built: Dict[str, object]) -> str:
    lines = [f"{built['sha256']}  {file_name}", "", "# 中のファイル"]
    lines += [f"{d}  {n}" for d, n in built["members"]]
    return "\n".join(lines) + "\n"


def describe(meta: Dict[str, str], col: Dict[str, object], built: Dict[str, object]) -> List[str]:
    return [
        f".gex の下書き：{meta['id']}（中のファイル {len(built['members'])} 件・外したキャッシュ {col['skipped']} 件・入口 {built['entry']}）",
        NOTE,
    ]
