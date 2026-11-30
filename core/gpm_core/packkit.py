# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-1：素材パックの一覧・権利メモ・SHA256 を作り、安全な名前で配布 ZIP にまとめる（価格や販売は扱わない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import os
import posixpath
import stat
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import ledger, safety, text
from . import selectai as S

MAX_FILES = 20
MAX_FILE_BYTES = 1_000_000
MAX_UNPACK_BYTES = 10_000_000
MAX_ZIP_MEMBERS = 200
ALLOWED_EXTS = frozenset({".gbr", ".pat", ".gpl", ".png", ".txt"})
BLOCKED_LICENSES = ("gpl", "agpl")
TRADEMARK_WORDS = ("photoshop", "adobe", "gimp公式")
NOTE = ("結果は目安です。このツールは価格や販売の設定を扱いません。"
        "素材の著作権・商標・ライセンスは配布前に自分の目で確かめてください")


class PackKitError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部通信はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def naive_extract_unsafe(dest_dir: Path, member_name: str) -> Path:
    """失敗の見本：ZIP の項目名を検査せずそのままつなぐ（Zip Slip のおそれ）。"""
    return Path(dest_dir) / member_name


def refuse_unsafe_license(license_name: str, pack_title: str = "") -> None:
    """GPL 混入や商標入りパック名を断る。"""
    low_lic = (license_name or "").strip().lower()
    if not low_lic:
        raise PackKitError("素材のライセンス表記を入れてください（例：CC0-1.0 / MIT）")
    if any(b in low_lic for b in BLOCKED_LICENSES):
        raise PackKitError("GPL 系ライセンスが混ざる素材パック見本は作成を止めます。権利表記を分け直してください")
    low_title = (pack_title or "").lower()
    if any(w in low_title for w in TRADEMARK_WORDS):
        raise PackKitError("他社の商標や「公式」を含むパック名は使えません")


def check_dir(folder, label: str = "フォルダ") -> Path:
    if folder is None or str(folder).strip() == "":
        raise PackKitError(f"{label}を選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise PackKitError(f"{label}は、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def _read_regular_nofollow(p: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise PackKitError(f"リンクまたは開けないファイルは読みません: {p.name}") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise PackKitError(f"ふつうのファイルだけを選びます: {p.name}")
        if st.st_size > MAX_FILE_BYTES:
            raise PackKitError(f"ファイルが大きすぎます（{MAX_FILE_BYTES // 1000}KB まで）: {p.name}")
        data = f.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise PackKitError(f"ファイルが大きすぎます（{MAX_FILE_BYTES // 1000}KB まで）: {p.name}")
    return data


def scan_assets(in_dir, pack_name: str, license_name: str, author_name: str) -> List[Dict[str, object]]:
    """素材フォルダ直下の許可拡張子ファイルだけを読み、SHA256 と安全な格納名を作る。"""
    src = check_dir(in_dir, "素材フォルダ")
    safe_pack = safety.safe_filename(text.check_user_text("パック名", pack_name, 40), default="asset-pack")
    lic = text.check_user_text("ライセンス", license_name, 40)
    author = text.check_user_text("作者名", author_name, 40)
    refuse_unsafe_license(lic, pack_name)
    entries = sorted((p for p in src.iterdir() if p.suffix.lower() in ALLOWED_EXTS), key=lambda p: p.name)
    if not entries:
        raise PackKitError("素材フォルダの直下に .gbr / .pat / .gpl / .png / .txt が見つかりません")
    if len(entries) > MAX_FILES:
        raise PackKitError(f"素材は {MAX_FILES} 件までにしてください")
    rows: List[Dict[str, object]] = []
    seen_names = set()
    for p in entries:
        if p.is_symlink():
            raise PackKitError(f"リンクのファイルは入れません: {p.name}")
        raw = _read_regular_nofollow(p)
        clean_name = safety.safe_filename(p.name, default="asset.dat")
        if clean_name in seen_names:
            raise PackKitError(f"安全なファイル名にすると名前が重なります: {clean_name}")
        seen_names.add(clean_name)
        digest = hashlib.sha256(raw).hexdigest()
        rows.append({
            "pack": safe_pack,
            "orig_name": p.name,
            "arc_name": f"{safe_pack}/{clean_name}",
            "ext": p.suffix.lower(),
            "size": len(raw),
            "sha256": digest,
            "license": lic,
            "author": author,
            "data": raw,
        })
    return rows


def check_zip_member(base_dir: Path, member_name: str) -> Path:
    """ZIP 内のメンバー名が base_dir の外へ出ないか検査する（Zip Slip 対策）。"""
    if not member_name or "\\" in member_name or member_name.startswith("/") or ":" in member_name.split("/")[0]:
        raise PackKitError(f"危険なパスを含む ZIP 項目です: {member_name}")
    parts = [pt for pt in posixpath.normpath(member_name).split("/") if pt not in ("", ".")]
    if any(pt == ".." for pt in member_name.split("/")) or not parts:
        raise PackKitError(f"親フォルダをさかのぼる ZIP 項目は拒否します: {member_name}")
    try:
        return safety.safe_join(base_dir, *parts)
    except safety.UnsafePathError as e:
        raise PackKitError(str(e)) from e


def inspect_zip_bytes(zip_path: Path, dest_dir: Path) -> List[str]:
    """ZIP を開いて展開せずに、メンバー名・実際の展開サイズ・シンボリックリンク属性を検査する。

    ヘッダーに書かれた大きさ（申告値）は信じない。中身を少しずつ読んで合計する。
    """
    total = 0
    names: List[str] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_MEMBERS:
            raise PackKitError(f"ZIP の項目が多すぎます（{MAX_ZIP_MEMBERS} 件まで）")
        for info in infos:
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise PackKitError(f"シンボリックリンクを含む ZIP は拒否します: {info.filename}")
            check_zip_member(dest_dir, info.filename)
            if info.is_dir() or info.filename.endswith("/"):
                names.append(info.filename)
                continue
            try:
                with zf.open(info, "r") as src:
                    while True:
                        chunk = src.read(64 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_UNPACK_BYTES:
                            raise PackKitError("展開後の合計サイズが大きすぎます（解凍爆弾のおそれ）")
            except PackKitError:
                raise
            except Exception as e:
                raise PackKitError(f"ZIP の項目が読めません: {info.filename}") from e
            names.append(info.filename)
    return names


def build_notice_text(rows: Sequence[Dict[str, object]]) -> str:
    first = rows[0]
    lines = [
        f"素材パック名: {first['pack']}",
        f"作者・権利表示: {first['author']}",
        f"ライセンス: {first['license']}",
        f"収録件数: {len(rows)} 件",
        "注意: ご利用前に必ず収録ファイルとライセンス表記を自分の目で確かめてください。",
        "",
        "SHA256 一覧:",
    ]
    for r in rows:
        lines.append(f"{r['sha256']}  {r['arc_name']}")
    return "\n".join(lines) + "\n"


def manifest_rows(rows: Sequence[Dict[str, object]]) -> List[List[str]]:
    out = [["収録パス", "拡張子", "サイズ(byte)", "ライセンス", "作者", "SHA256"]]
    for r in rows:
        out.append([
            ledger.cell_safe(str(r["arc_name"])),
            ledger.cell_safe(str(r["ext"])),
            str(r["size"]),
            ledger.cell_safe(str(r["license"])),
            ledger.cell_safe(str(r["author"])),
            str(r["sha256"]),
        ])
    return out


def write_zip_bytes(zip_path: Path, rows: Sequence[Dict[str, object]], notice_text: str) -> None:
    pack = str(rows[0]["pack"])
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for r in rows:
            zi = zipfile.ZipInfo(str(r["arc_name"]), date_time=(2026, 11, 25, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, bytes(r["data"]))
        ni = zipfile.ZipInfo(f"{pack}/PACK-NOTICE.txt", date_time=(2026, 11, 25, 0, 0, 0))
        ni.external_attr = 0o644 << 16
        zf.writestr(ni, notice_text.encode("utf-8"))


def describe(rows: Sequence[Dict[str, object]]) -> List[str]:
    total = sum(int(r["size"]) for r in rows)
    return [
        f"素材点検：{len(rows)} 件（合計 {total} byte、ライセンス：{rows[0]['license']}）",
        NOTE,
    ]
