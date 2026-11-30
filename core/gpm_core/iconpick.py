# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-25：手元の図形を名前で探して入れる（ネットからは取らない。GIMP なしで動く）。

- 探すのは、選んだフォルダの直下にある PNG だけ（リンクはたどらない）
- 照会はファイル名の部分一致（大文字小文字を区別しない）。パスや URL は受け付けない
- ライセンスの一文があれば（同じ名前の .license、またはフォルダの LICENSE.txt）それを添える。判断はしない
"""
from __future__ import annotations

import os
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional

from . import pngio
from . import selectai as S

MAX_HITS = 20
MAX_QUERY = 40
MAX_BYTES = 1_000_000
MAX_PIXELS = 1_000_000

NOTE = ("結果は目安です。このツールはネットから図形を取りません。"
        "手元のフォルダの直下にある PNG を、名前で探しただけです。"
        "ライセンスの適否は判断していません。最後は、自分の目と権利の表示を確かめてください")


class IconPickError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """図形を作るモデルや、ネットの素材の API は使わない。"""
    S.refuse_real_model(path)


def refuse_net() -> None:
    raise IconPickError("このツールは、ネットから図形を取りません。手元のフォルダにある PNG だけを探します")


def naive_would_fetch(url: str, queued: List[str]) -> None:
    """失敗の見本：URL から取ろうとする（実際には取らない）。"""
    queued.append(url)


def check_query(q: str) -> str:
    s = unicodedata.normalize("NFC", (q or "").strip())
    if not s:
        raise IconPickError("探す名前を入れてください")
    if len(s) > MAX_QUERY:
        raise IconPickError(f"探す文字が長すぎます（{MAX_QUERY} 文字まで）")
    if any(c in s for c in "/\\") or ".." in s or s.lower().startswith(("http://", "https://", "ftp://")):
        raise IconPickError("探す名前に、場所や URL は書けません。名前の一部だけを入れてください")
    return s


def check_dir(path) -> Path:
    if path is None or str(path).strip() == "":
        raise IconPickError("探すフォルダを選んでください")
    if str(path).lower().startswith(("http://", "https://", "ftp://")):
        raise IconPickError("このツールは、ネットの場所からはフォルダを開きません。手元のフォルダを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_dir():
        raise IconPickError("探す場所は、リンクではない、ふつうのフォルダを選んでください")
    return p


def _license_for(folder: Path, name: str) -> str:
    side = folder / (Path(name).stem + ".license")
    shared = folder / "LICENSE.txt"
    for cand in (side, shared):
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            if cand.stat().st_size > 4000:
                continue
            text = cand.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            if text:
                return text[0][:200]
        except OSError:
            continue
    return "（ライセンスのファイルなし）"


def find_icons(folder, query: str) -> List[Dict[str, str]]:
    folder = check_dir(folder)
    q = check_query(query).casefold()
    hits: List[Dict[str, str]] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        raise IconPickError("フォルダを読めません") from None
    for name in names:
        if not name.lower().endswith(".png"):
            continue
        if q not in name.casefold():
            continue
        p = folder / name
        if p.is_symlink() or not p.is_file() or p.parent != folder:
            continue
        hits.append({"name": name, "path": str(p), "license": _license_for(folder, name)})
        if len(hits) > MAX_HITS:
            raise IconPickError(f"ヒットが多すぎます（{MAX_HITS} 件まで）。探す名前を細かくしてください")
    return hits


def read_png(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise IconPickError("図形のファイルは、リンクではない、ふつうのファイルを選んでください")
    if p.stat().st_size > MAX_BYTES:
        raise IconPickError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    data = p.read_bytes()
    w, h, ch, rows = pngio.read(data, max_pixels=MAX_PIXELS)
    if ch == 4:
        return b"".join(rows), w, h
    # expand to RGBA
    out = bytearray()
    rgba = pngio.to_rgba(w, ch, rows)
    for row in rgba:
        for r, g, b, a in row:
            out.extend((r, g, b, a))
    return bytes(out), w, h


def describe(hits: List[Dict[str, str]], query: str) -> List[str]:
    if not hits:
        lines = [f"「{query}」に合う PNG は、手元のフォルダにありませんでした"]
    else:
        lines = [f"「{query}」に合う PNG が {len(hits)} 件（ネットからは取っていない）"]
        for h in hits[:8]:
            lines.append(f"  {h['name']}：{h['license']}")
    lines.append(NOTE)
    return lines
