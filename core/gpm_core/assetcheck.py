# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-57：フォルダ直下の PNG の大きさと透明の目安を一覧にする（外部検索・透かし AI 判定はしない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Dict, List, Optional

from . import ledger, pngio, safety
from . import selectai as S

MAX_FILES = 20
MAX_BYTES = 1_000_000
MIN_EDGE_DEFAULT = 400
NOTE = ("結果は目安です。このツールは外部の逆画像検索や透かし判定 AI を使いません。"
        "画素数・縦横比・半透明画素の有無を並べただけです。利用規約や権利の許諾は、"
        "配布元の契約書と画像の中身を自分の目で確かめてください")


class AssetCheckError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや外部画像検索はこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_reverse_search() -> None:
    raise AssetCheckError("外部の逆画像検索や透かし判定 API は使いません。手元の画素と寸法だけを見ます")


def naive_trust_filename(filename: str) -> bool:
    """失敗の見本：ファイル名に ok が入っているだけで安全な素材だと決めつける。"""
    return "ok" in filename.lower()


def _read_nofollow(path: Path) -> bytes:
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        st = os.fstat(fd)
        if st.st_size > MAX_BYTES:
            raise AssetCheckError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as e:
        if getattr(e, "errno", None) == 40:
            raise AssetCheckError(f"リンクのファイルは開きません：{path.name}") from e
        raise AssetCheckError(f"ファイルを読めません：{path.name}") from e
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_BYTES:
        raise AssetCheckError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
    return data


def _check_dir(folder, label: str) -> Path:
    if folder is None or str(folder).strip() == "":
        raise AssetCheckError(f"{label}を選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise AssetCheckError(f"{label}は、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def scan_assets(folder, min_edge: int = MIN_EDGE_DEFAULT) -> List[Dict[str, str]]:
    if isinstance(min_edge, bool) or not isinstance(min_edge, int) or min_edge < 16 or min_edge > 4000:
        raise AssetCheckError("短い辺の目安は 16〜4000 画素にしてください")
    src = _check_dir(folder, "調べるフォルダ")
    entries = sorted(src.iterdir(), key=lambda x: x.name.lower())
    files = [x for x in entries if not x.is_symlink() and x.is_file() and x.suffix.lower() == ".png"]
    if not files:
        raise AssetCheckError("フォルダの直下に PNG がありません")
    if len(files) > MAX_FILES:
        raise AssetCheckError(f"PNG が多すぎます（{MAX_FILES} 件まで）")
    items: List[Dict[str, str]] = []
    for f in files:
        raw = _read_nofollow(f)
        try:
            w, h, ch, rows = pngio.read(raw, max_pixels=1_000_000)
        except Exception as e:
            raise AssetCheckError(f"PNG として読めません：{f.name}") from e
        res_note = f"小さい({min_edge}px未満)" if min(w, h) < min_edge else "基準画素数以上"
        mid_alpha = False
        if ch == 4:
            for row in rows:
                for i in range(3, len(row), 4):
                    a = row[i]
                    if 0 < a < 255:
                        mid_alpha = True
                        break
                if mid_alpha:
                    break
        alpha_note = "半透明画素あり(透かしの目安・断定なし)" if mid_alpha else "半透明画素なし(断定なし)"
        items.append({
            "name": f.name,
            "size": f"{w}×{h}",
            "res_note": res_note,
            "alpha_note": alpha_note,
            "sha256": hashlib.sha256(raw).hexdigest()[:16],
        })
    return items


def rows_for_csv(items: List[Dict[str, str]]) -> List[List[str]]:
    out = [["ファイル名", "大きさ", "解像度の目安", "半透明の目安", "SHA256(先頭16)"]]
    for it in items:
        out.append([
            ledger.cell_safe(it["name"]),
            it["size"],
            it["res_note"],
            it["alpha_note"],
            it["sha256"],
        ])
    return out


def describe(items: List[Dict[str, str]], min_edge: int) -> List[str]:
    low = sum(1 for it in items if "小さい" in it["res_note"])
    return [
        f"{len(items)} 件の PNG を調べました（{min_edge}px 未満：{low} 件・透かし AI 判定はしない）",
        NOTE,
    ]
