# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-32：同じ画素の画像を探す（似ているかのモデルは使わない。GIMP なしで動く）。

- 手元のフォルダの直下にある PNG を、ファイルのハッシュと画素のハッシュで比べる
- imagehash などの、似ているかを出すツールは使わない。ファイルは消さない
"""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import pngio
from . import selectai as S

MAX_FILES = 20
MAX_BYTES = 1_000_000
MAX_PIXELS = 1_000_000
REPORT = "dup-find.csv"
NOTE = ("結果は目安です。このツールは似ているかのモデルを動かしていません。"
        "手元の PNG の、ファイルの中身と画素が同じかを比べただけです。"
        "似た写真の検索にはなりません。最後は、自分の目で確かめてください")


class DupFindError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    S.refuse_real_model(path)


def refuse_lib() -> None:
    raise DupFindError("このツールは、imagehash などの、似ているかを出すツールを使いません。同じ画素かを手元で比べます")


def naive_by_name(names: List[str]) -> List[List[str]]:
    """失敗の見本：中身を見ず、名前が同じものだけを同じとみなす。"""
    buckets: Dict[str, List[str]] = {}
    for n in names:
        buckets.setdefault(Path(n).name, []).append(n)
    return [v for v in buckets.values() if len(v) >= 2]


def check_folder(folder: str) -> Path:
    p = Path(folder)
    try:
        st = os.lstat(p)
    except OSError:
        raise DupFindError("探すフォルダは、リンクではない、ふつうのフォルダを選んでください") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise DupFindError("探すフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return p


def list_pngs(folder: str) -> List[Path]:
    p = check_folder(folder)
    hits: List[Path] = []
    for child in sorted(p.iterdir(), key=lambda x: x.name.lower()):
        if child.is_symlink() or not child.is_file():
            continue
        if child.suffix.lower() != ".png":
            continue
        if child.stat().st_size > MAX_BYTES:
            raise DupFindError(f"{child.name} が大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
        hits.append(child)
        if len(hits) > MAX_FILES:
            raise DupFindError(f"ファイルが多すぎます（{MAX_FILES} 件まで）")
    if not hits:
        raise DupFindError("フォルダの直下に、比べる PNG がありません")
    return hits


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        n = 0
        while True:
            buf = os.read(fd, 65536)
            if not buf:
                break
            n += len(buf)
            if n > MAX_BYTES:
                raise DupFindError(f"{path.name} が大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
            h.update(buf)
    finally:
        os.close(fd)
    return h.hexdigest()


def pixel_sha(path: Path) -> str:
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise DupFindError(f"{path.name} が大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    try:
        w, h, ch, rows = pngio.read(raw, max_pixels=MAX_PIXELS)
        if ch == 4:
            pix = b"".join(rows)
        else:
            rgba = pngio.to_rgba(w, ch, rows)
            pix = bytes(c for row in rgba for px in row for c in px)
    except Exception:
        raise DupFindError(f"{path.name} の PNG を読めませんでした") from None
    return hashlib.sha256(pix).hexdigest()


def scan(folder: str) -> List[Dict[str, str]]:
    files = list_pngs(folder)
    rows: List[Dict[str, str]] = []
    by_pix: Dict[str, List[Dict[str, str]]] = {}
    for p in files:
        rec = {"name": p.name, "file_sha": file_sha(p), "pixel_sha": pixel_sha(p), "group": ""}
        rows.append(rec)
        by_pix.setdefault(rec["pixel_sha"], []).append(rec)
    gid = 0
    for recs in by_pix.values():
        if len(recs) < 2:
            recs[0]["group"] = "—"
            continue
        gid += 1
        label = f"同じ画素 {gid}"
        for r in recs:
            r["group"] = label
    return rows


def dup_groups(rows: List[Dict[str, str]]) -> int:
    return len({r["group"] for r in rows if r["group"] not in ("", "—")})


def describe(rows: List[Dict[str, str]]) -> str:
    n = dup_groups(rows)
    if n == 0:
        return f"{len(rows)} 件を比べ、同じ画素の組はありませんでした（似ているかのモデルは使わない）"
    return f"{len(rows)} 件を比べ、同じ画素の組が {n} 組ありました（似ているかのモデルは使わない）"


def report_rows(rows: List[Dict[str, str]]) -> List[List[str]]:
    out = [["名前", "グループ", "画素のハッシュ", "ファイルのハッシュ"]]
    for r in rows:
        out.append([r["name"], r["group"], r["pixel_sha"][:12], r["file_sha"][:12]])
    return out
