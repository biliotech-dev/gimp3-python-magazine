# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-21：画像に付いた出自の情報を読む（真正性は証明しない。GIMP なしで動く）。

- ファイルの中から、出自の箱（jumb / c2pa / caBX など）の種類と大きさだけを出す
- 署名は確かめない。真正性は証明しない。書き込みも署名もしない
- c2pa-python などの外のツールは使わない。ネットの場所は開かない
- 見本は組み立てた PNG。実際の C2PA 署名つきファイルでは未検証
"""
from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import pngio
from . import selectai as S

MAX_BYTES = 1_000_000
MAX_BOXES = 40
MARKS = (b"jumb", b"jumd", b"c2pa", b"caBX", b"c2pa")  # caBX は PNG の塊の名前

NOTE = ("結果は目安です。このツールは出自の情報の箱を探しただけです。"
        "署名は確かめていません。真正性は証明しません。"
        "見本は組み立てたファイルです。実際の C2PA 署名つきファイルでは未検証です。"
        "最後は、自分の目と、必要なら専用の確認のツールで確かめてください")


class C2pError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """出自を証明するモデルや、外の C2PA のツールは使わない。"""
    S.refuse_real_model(path)


def refuse_lib() -> None:
    raise C2pError("このツールは、c2pa-python などの外のツールを使いません。署名の確認も、書き込みもしません")


def refuse_sign() -> None:
    raise C2pError("このツールは、出自の情報を書き込んだり、署名したりしません。読むだけです。真正性は証明しません")


def naive_trust(found: bool) -> str:
    """失敗の見本：箱があるだけで『正しい』と言い切る。"""
    return "正しい出自です" if found else "出自がありません"


def _read_file_nofollow(path: Path) -> bytes:
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        st = os.fstat(fd)
        if st.st_size > MAX_BYTES:
            raise C2pError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
        data = os.read(fd, MAX_BYTES + 1)
    except OSError as e:
        if getattr(e, "errno", None) == 40:  # ELOOP
            raise C2pError("ファイルは、リンクではない、ふつうのファイルを選んでください") from e
        raise C2pError("ファイルを読めません") from e
    finally:
        if fd is not None:
            os.close(fd)
    if len(data) > MAX_BYTES:
        raise C2pError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    return data


def check_local_file(path) -> Path:
    if path is None or str(path).strip() == "":
        raise C2pError("調べるファイルを選んでください")
    text = str(path)
    if text.lower().startswith(("http://", "https://", "ftp://")):
        raise C2pError("このツールは、ネットの場所からはファイルを取りません。手元のファイルを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise C2pError("ファイルは、リンクではない、ふつうのファイルを選んでください")
    return p


def _png_chunks(data: bytes) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not data.startswith(pngio.SIGNATURE):
        return out
    pos = len(pngio.SIGNATURE)
    n = 0
    while pos + 8 <= len(data) and n < MAX_BOXES:
        ln, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if pos + 12 + ln > len(data):
            break
        typ = kind.decode("latin-1", "replace")
        out.append({"kind": typ, "size": ln, "where": "png"})
        n += 1
        if kind == b"IEND":
            break
        pos += 12 + ln
    return out


def _scan_marks(data: bytes) -> List[Dict[str, Any]]:
    """ファイル全体から、出自に使う印の位置を出す（中の署名は読まない）。"""
    hits: List[Dict[str, Any]] = []
    for mark in (b"jumb", b"jumd", b"c2pa", b"caBX"):
        start = 0
        while len(hits) < MAX_BOXES:
            i = data.find(mark, start)
            if i < 0:
                break
            hits.append({"kind": mark.decode("latin-1"), "size": None, "where": f"offset {i}"})
            start = i + 4
    return hits


def parse_bytes(data: bytes) -> Dict[str, Any]:
    if len(data) > MAX_BYTES:
        raise C2pError(f"ファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    chunks = _png_chunks(data)
    marks = _scan_marks(data)
    kinds = {c["kind"] for c in chunks} | {m["kind"] for m in marks}
    found = bool({"jumb", "jumd", "c2pa", "caBX"} & kinds)
    return {"found": found, "chunks": chunks, "marks": marks}


def read_file(path) -> Dict[str, Any]:
    p = check_local_file(path)
    return parse_bytes(_read_file_nofollow(p))


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def sample_bytes() -> bytes:
    """記事とテストで使う見本。1×1 の PNG に、署名のない出自の箱（caBX）を足しただけ。"""
    base = pngio.write(1, 1, 4, [bytes((200, 200, 200, 255))])
    # IEND の前に、印だけを入れた塊を差し込む（公式の C2PA の形をまねた署名ではない）
    label = "見本（署名なし）".encode("utf-8")
    body = b"jumb" + struct.pack(">I", len(label)) + label
    cabx = _chunk(b"caBX", body)
    iend = base.rfind(b"IEND")
    # rfind は種類の位置。塊の先頭は 4 バイト前
    insert = iend - 4
    return base[:insert] + cabx + base[insert:]


def describe(doc: Dict[str, Any]) -> List[str]:
    if doc.get("found"):
        kinds = []
        for c in doc.get("chunks") or []:
            if c["kind"] in ("caBX", "jumb", "jumd", "c2pa"):
                kinds.append(f"{c['kind']}（{c['size']} バイト）")
        extra = "、".join(kinds) or "印あり"
        lines = [f"出自の箱を見つけました（{extra}）。真正性は証明しません"]
    else:
        lines = ["出自の箱は見つかりませんでした。真正性は証明しません"]
    lines.append(NOTE)
    return lines


def report_rows(doc: Dict[str, Any]) -> List[List[str]]:
    rows = [["場所", "種類", "大きさ"]]
    for c in doc.get("chunks") or []:
        if c["kind"] in ("caBX", "jumb", "jumd", "c2pa") or c["kind"] in ("IHDR", "IDAT", "IEND"):
            rows.append([str(c.get("where") or ""), c["kind"], str(c.get("size") if c.get("size") is not None else "")])
    if len(rows) == 1:
        rows.append(["（なし）", "", ""])
    return rows
