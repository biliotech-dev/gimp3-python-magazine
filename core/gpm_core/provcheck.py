# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-47：画像の来歴の箱と手がかりを一覧にする（生成AIかの判定はしない。GIMP なしで動く）。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from . import c2pread, ledger
from . import selectai as S

MAX_FILES = 20
MAX_BYTES = 1_000_000
HINTS = (b"trainedAlgorithmicMedia", b"digitalSourceType", b"Software")
NOTE = ("結果は目安です。このツールは箱の種類と未検証の手がかり文字列を並べただけです。"
        "署名は確かめていません。来歴がないことは『人が撮った』の証明にはなりません。"
        "最後は、自分の目と必要なら専用の確認のツールで確かめてください")


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや有料 API、外部呼び出しはこのツールでは動かさない。"""
    S.refuse_real_model(path)


class ProvCheckError(ValueError):
    pass


def refuse_detector(path: Optional[str] = None) -> None:
    """生成AI判定モデルや c2pa-python の署名検証は動かさない。"""
    S.refuse_real_model(path)
    raise ProvCheckError("生成AIかどうかを判定するモデルや、c2pa-python の署名検証は使いません。箱と未検証の手がかりを並べるだけです")


def naive_judge(has_mark: bool) -> str:
    """失敗の見本：来歴の箱がないだけで『生成AIではない』と言い切る。"""
    return "来歴の箱あり（AI と断定）" if has_mark else "来歴なし（生成AIではない）"


def _read_nofollow(path: Path) -> bytes:
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        st = os.fstat(fd)
        if st.st_size > MAX_BYTES:
            raise ProvCheckError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as e:
        if getattr(e, "errno", None) == 40:
            raise ProvCheckError(f"リンクのファイルは開きません：{path.name}") from e
        raise ProvCheckError(f"ファイルを読めません：{path.name}") from e
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_BYTES:
        raise ProvCheckError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
    return data


def _check_folder(folder) -> Path:
    if folder is None or str(folder).strip() == "":
        raise ProvCheckError("探すフォルダを選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise ProvCheckError("探すフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return p


def scan_folder(folder) -> List[Dict[str, str]]:
    """直下の PNG / JPEG から来歴の箱と未検証の手がかり文字列を探す。生成AIかの判定はしない。"""
    p = _check_folder(folder)
    entries = sorted(p.iterdir(), key=lambda x: x.name.lower())
    files = [x for x in entries if not x.is_symlink() and x.is_file()
             and x.suffix.lower() in (".png", ".jpg", ".jpeg")]
    if not files:
        raise ProvCheckError("フォルダの直下に PNG・JPEG がありません")
    if len(files) > MAX_FILES:
        raise ProvCheckError(f"画像が多すぎます（{MAX_FILES} 件まで）")
    rows: List[Dict[str, str]] = []
    for f in files:
        data = _read_nofollow(f)
        doc = c2pread.parse_bytes(data)
        boxes = sorted({b["kind"] for b in doc["marks"] + doc["chunks"] if b["kind"] in ("jumb", "jumd", "c2pa", "caBX")})
        hints = [h.decode("ascii") for h in HINTS if h in data]
        rows.append({
            "file": f.name,
            "boxes": "+".join(boxes) if boxes else "なし",
            "hints": "+".join(hints) if hints else "なし",
            "limit": "人が撮ったとも生成AIとも断定しない（来歴なし＝人が撮った、ではない）",
        })
    return rows


def rows_for_csv(items: List[Dict[str, str]]) -> List[List[str]]:
    out = [["ファイル", "来歴の箱（未検証）", "手がかり文字列（未検証）", "判定の限界"]]
    for it in items:
        out.append([
            ledger.cell_safe(it["file"]),
            ledger.cell_safe(it["boxes"]),
            ledger.cell_safe(it["hints"]),
            ledger.cell_safe(it["limit"]),
        ])
    return out


def describe(items: List[Dict[str, str]]) -> List[str]:
    marked = sum(1 for it in items if it["boxes"] != "なし" or it["hints"] != "なし")
    return [
        f"{len(items)} 件の画像から来歴の箱と手がかりを調べました（手がかりあり {marked} 件。生成AIかの判定はしていない）",
        NOTE,
    ]
