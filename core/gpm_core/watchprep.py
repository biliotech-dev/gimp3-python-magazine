# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-52：選んだ受信フォルダの PNG を 1 回分だけ別フォルダへ控え書き出しする（常駐監視はしない。GIMP なしで動く）。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from . import ledger, pngio, safety, strictjson
from . import selectai as S

MAX_FILES = 20
MAX_BYTES = 1_000_000
MAX_LEDGER_BYTES = 65_536
NOTE = ("結果は目安です。このツールは常駐してフォルダを見張りません（watchdog 等も使わない）。"
        "選んだ入力フォルダの PNG を 1 回分だけ別フォルダへ控え書き出ししただけです。"
        "元のフォルダのファイルは消さず、書き換えもしません。最後は、自分の目で確かめてください")


class WatchPrepError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI モデルや常駐サービスはこのツールでは動かさない。"""
    S.refuse_real_model(path)


def refuse_daemon() -> None:
    raise WatchPrepError("常駐監視（watchdog や OS サービス登録）はしません。1 回分だけ手元で進めます")


def naive_same_dir(in_dir: Path, name: str) -> Path:
    """失敗の見本：入力と同じフォルダへ書き出してしまい、無限ループの原因を作る。"""
    return Path(in_dir) / name


def _read_nofollow(path: Path) -> bytes:
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        st = os.fstat(fd)
        if st.st_size > MAX_BYTES:
            raise WatchPrepError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as e:
        if getattr(e, "errno", None) == 40:
            raise WatchPrepError(f"リンクのファイルは開きません：{path.name}") from e
        raise WatchPrepError(f"ファイルを読めません：{path.name}") from e
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_BYTES:
        raise WatchPrepError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）：{path.name}")
    return data


def _check_dir(folder, label: str) -> Path:
    if folder is None or str(folder).strip() == "":
        raise WatchPrepError(f"{label}を選んでください")
    p = Path(folder)
    if p.is_symlink() or not p.is_dir():
        raise WatchPrepError(f"{label}は、リンクではない、ふつうのフォルダを選んでください")
    return safety.chosen_base(p)


def scan_inbox(in_dir, out_dir=None) -> List[Dict[str, str]]:
    """直下の PNG だけを 1 回分読み、大きさ・SHA256 を集める。出力先が同じなら断る。"""
    src = _check_dir(in_dir, "入力フォルダ")
    if out_dir is not None and str(out_dir).strip() != "":
        dst = _check_dir(out_dir, "書き出し先のフォルダ")
        if src == dst:
            raise WatchPrepError("入力フォルダと書き出し先のフォルダは別の場所にしてください")
    entries = sorted(src.iterdir(), key=lambda x: x.name.lower())
    files = [x for x in entries if not x.is_symlink() and x.is_file() and x.suffix.lower() == ".png"]
    if not files:
        raise WatchPrepError("入力フォルダの直下に PNG がありません")
    if len(files) > MAX_FILES:
        raise WatchPrepError(f"PNG が多すぎます（{MAX_FILES} 件まで）")
    items: List[Dict[str, str]] = []
    for f in files:
        raw = _read_nofollow(f)
        try:
            w, h, ch, _rows = pngio.read(raw, max_pixels=1_000_000)
        except Exception as e:
            raise WatchPrepError(f"PNG として読めません：{f.name}") from e
        digest = hashlib.sha256(raw).hexdigest()[:16]
        safe = safety.safe_filename(f.stem, default="item") + ".png"
        items.append({"src": f.name, "out": safe, "size": f"{w}×{h}", "ch": str(ch), "sha256": digest})
    return items


def load_seen_hashes(ledger_path: Path) -> List[str]:
    if not ledger_path.exists():
        return []
    raw = strictjson.read_text_file(ledger_path, MAX_LEDGER_BYTES)
    obj = strictjson.load_json_text(raw, MAX_LEDGER_BYTES)
    top = strictjson.keys("処理済み台帳", obj, ("seen",))
    arr = strictjson.array("seen", top["seen"], 500)
    return [str(x) for x in arr]


def rows_for_csv(items: List[Dict[str, str]]) -> List[List[str]]:
    out = [["元のPNG", "控えファイル名", "大きさ", "SHA256(先頭16)"]]
    for it in items:
        out.append([
            ledger.cell_safe(it["src"]),
            ledger.cell_safe(it["out"]),
            it["size"],
            it["sha256"],
        ])
    return out


def describe(items: List[Dict[str, str]]) -> List[str]:
    return [
        f"{len(items)} 件の PNG を 1 回分だけ調べました（常駐監視はしない）",
        NOTE,
    ]
