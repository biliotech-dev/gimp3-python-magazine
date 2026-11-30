# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-18：スタイルファイル（.asl）から、分かった項目だけを読む（全部は移せない）。

- 自作の読み取りだけ。外のライブラリは入れない。eval・pickle は使わない（T02・T07）
- ファイルはリンクをたどらずに開き、大きさ・スタイルの数に上限（T03）
- 見本は組み立てたファイル。Photoshop が保存したファイルでは未検証
- 効果を GIMP にそのまま掛けることはしない。報告だけを書く
"""
from __future__ import annotations

import errno
import os
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import atn as A

MAX_BYTES = 1_000_000
MAX_STYLES = 40
NOTE = "結果は目安です。全部のスタイルが読めるとは限りません。見本は組み立てたファイルです。Photoshop が保存したファイルでは未検証です。効果を GIMP にそのまま掛けることはしていません。最後は、自分の目で確かめてください"

EFFECTS = {
    "SoFi": "カラーオーバーレイ",
    "DrSh": "ドロップシャドウ",
    "FrFX": "境界線",
    "IrSh": "インナーシャドウ",
    "OrGl": "光彩（外側）",
    "IrGl": "光彩（内側）",
    "ebbl": "ベベルとエンボス",
    "ChFX": "サテン",
    "GrFl": "グラデーションオーバーレイ",
    "patternFill": "パターンオーバーレイ",
}


class AslError(ValueError):
    pass


def _read_file_nofollow(path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    if not getattr(os, "O_NOFOLLOW", 0) and os.path.islink(path):
        raise AslError("スタイルのファイルにリンク（ショートカット）は使えません")
    try:
        fd = os.open(path, flags)
    except OSError as e:
        if e.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)) or os.path.islink(path):
            raise AslError("スタイルのファイルにリンク（ショートカット）は使えません") from None
        raise AslError("スタイルのファイルがないか、開けません") from None
    try:
        st = os.fstat(fd)
        import stat as _st
        if not _st.S_ISREG(st.st_mode):
            raise AslError("スタイルのファイルが、ふつうのファイルではありません")
        if st.st_size > MAX_BYTES:
            raise AslError(f"スタイルのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
        data = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        raise AslError(f"スタイルのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    if not data:
        raise AslError("スタイルのファイルが空です")
    return data


def check_local_file(path) -> Path:
    if path is None or str(path).strip() == "":
        raise AslError("スタイルのファイル（.asl）を選んでください")
    text = str(path)
    if text.lower().startswith(("http://", "https://", "ftp://")):
        raise AslError("このツールは、ネットの場所からはファイルを取りません。手元のファイルを選んでください")
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise AslError("スタイルのファイルは、リンクではない、ふつうのファイルを選んでください")
    return p


def _desc(r: A.Reader) -> Dict[str, Any]:
    ver = r.u32()
    if ver != 16:
        raise AslError(f"記述子の版 {ver} は扱いません（16 だけ）")
    return A._object(r)


def _effects(lefx: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(lefx, dict):
        return out
    items = lefx.get("items") or {}
    for key, val in items.items():
        label = EFFECTS.get(key, f"未対応（{key}）")
        enabled = True
        if isinstance(val, dict):
            it = val.get("items") or {}
            if "enab" in it:
                enabled = bool(it["enab"])
        out.append({"key": key, "label": label, "enabled": enabled})
    return out


def parse_bytes(data: bytes) -> Dict[str, Any]:
    if len(data) > MAX_BYTES:
        raise AslError(f"スタイルのファイルが大きすぎます（{MAX_BYTES // 1_000_000}MB まで）")
    r = A.Reader(data)
    ver = r.u16()
    if ver != 2:
        raise AslError(f"スタイルファイルの版 {ver} は扱いません（2 だけ）")
    magic = r.raw(4)
    if magic != b"8BSL":
        raise AslError("スタイルファイルの印（8BSL）がありません")
    pat_ver = r.u16()
    if pat_ver != 3:
        raise AslError(f"模様の節の版 {pat_ver} は扱いません（3 だけ）")
    pat_len = r.u32()
    if pat_len > A.MAX_RAW:
        raise AslError("模様の節が大きすぎます")
    r.raw(pat_len)  # 中は開かない・使わない
    n = r.u32()
    if n > MAX_STYLES:
        raise AslError(f"スタイルが多すぎます（{MAX_STYLES} 個まで）")
    styles = []
    for _ in range(n):
        ident = _desc(r)
        info = _desc(r)
        items = ident.get("items") or {}
        name = items.get("Nm  ") or items.get("Nm") or ""
        sid = items.get("Idnt") or ""
        info_items = info.get("items") or {}
        effects = _effects(info_items.get("Lefx"))
        styles.append({"name": name if isinstance(name, str) else str(name),
                       "id": sid if isinstance(sid, str) else "",
                       "effects": effects})
    return {"version": ver, "styles": styles}


def read_asl(path) -> Dict[str, Any]:
    p = check_local_file(path)
    return parse_bytes(_read_file_nofollow(p))


def build_asl(styles: Sequence[Tuple[str, str, Sequence[Tuple[str, bytes]]]]) -> bytes:
    """[(名前, ID, [(効果キー, 効果オブジェクトのバイト)])] から、版 2 の .asl を組み立てる。"""
    body = b"8BSL" + struct.pack(">H", 3) + struct.pack(">I", 0) + struct.pack(">I", len(styles))
    for name, sid, effects in styles:
        ident = struct.pack(">I", 16) + A._w_obj("null", [
            ("Nm  ", "TEXT", A._w_ustr(name)),
            ("Idnt", "TEXT", A._w_ustr(sid)),
        ])
        lefx_items = [(key, "Objc", payload) for key, payload in effects]
        lefx = A._w_obj("Lefx", lefx_items)
        info = struct.pack(">I", 16) + A._w_obj("Styl", [
            ("documentMode", "long", struct.pack(">i", 3)),
            ("Lefx", "Objc", lefx),
        ])
        body += ident + info
    return struct.pack(">H", 2) + body


def sample_bytes() -> bytes:
    """記事とテストで使う見本。カラーオーバーレイだけが分かって読める。"""
    clr = A._w_obj("RGBC", [
        ("Rd  ", "doub", struct.pack(">d", 40.0)),
        ("Grn ", "doub", struct.pack(">d", 80.0)),
        ("Bl  ", "doub", struct.pack(">d", 200.0)),
    ])
    sofi = A._w_obj("SoFi", [
        ("enab", "bool", b"\x01"),
        ("Clr ", "Objc", clr),
        ("Opct", "UntF", b"#Prc" + struct.pack(">d", 80.0)),
    ])
    return build_asl([("青い重ね", "00000000-0000-0000-0000-000000000001", [("SoFi", sofi)])])


def naive_eval(data: bytes, executed: List[str]) -> None:
    """失敗の見本：中身を、確認せずにコードとして実行しようとする。"""
    executed.append("eval")


def describe(doc: Dict[str, Any]) -> List[str]:
    styles = doc.get("styles") or []
    lines = [f"スタイル {len(styles)} 個を読みました（全部は移せない）"]
    for s in styles:
        names = "、".join(e["label"] for e in s.get("effects") or []) or "（効果なし）"
        lines.append(f"「{s.get('name') or '（無名）'}」：{names}")
    lines.append(NOTE)
    return lines


def report_rows(doc: Dict[str, Any]) -> List[List[str]]:
    rows = [["名前", "効果", "有効"]]
    for s in doc.get("styles") or []:
        for e in s.get("effects") or []:
            rows.append([s.get("name") or "", e["label"], "はい" if e.get("enabled") else "いいえ"])
        if not s.get("effects"):
            rows.append([s.get("name") or "", "（効果なし）", ""])
    return rows
