# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""フォントのファイルを「開かずに」調べる（core.text）。標準ライブラリだけで動く。

フォントは、中で複雑な処理が走るファイルです。過去には、細工したフォントで
パソコンを乗っ取れる不具合も見つかっています（Microsoft MS11-087・MS15-078）。
この部品は、フォントを OS や GIMP に読み込ませずに、ファイルの決まった場所だけを読みます。

- 読むもの：名前の表（name）の、名前・バージョン・著作権・ライセンス・ライセンスの URL
           OS/2 の表の fsType（埋め込みの許可の印）
           fsType は、PDF などの文書にフォントを埋め込んでよいかの印。
           画像やチラシに文字を描いてよいかの判定ではない。ライセンスの文書とも別のもの
- 読めるもの：TrueType・OpenType（.ttf .otf）と、その集まり（.ttc .otc）
- すべての位置と長さを、ファイルの大きさと比べてから読む
- ライセンスを「判定」はしない。書かれていることを見せるだけ
  （「OFL の記載あり」は、欄にその文言があったという手がかり。使ってよいことの保証ではない）
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

MAX_FONT_BYTES = 64 * 1024 * 1024
MAX_FACES = 64
MAX_TABLES = 128
MAX_NAME_RECORDS = 4096
MAX_STRING = 8192
FONT_EXTS = {".ttf", ".otf", ".ttc", ".otc"}

# 名前の表の番号（OpenType の仕様）
NAME_IDS = {0: "copyright", 1: "family", 2: "subfamily", 4: "full_name", 5: "version",
            13: "license", 14: "license_url", 16: "typo_family"}


class FontInfoError(ValueError):
    """フォントのファイルとして読めないときのエラー。"""


@dataclass
class FontFace:
    index: int
    kind: str                                    # TrueType / CFF
    names: Dict[str, str] = field(default_factory=dict)
    names_ja: Dict[str, str] = field(default_factory=dict)
    fs_type: Optional[int] = None

    @property
    def family(self) -> str:
        return self.names.get("typo_family") or self.names.get("family", "")


def _u16(b, o):
    if o + 2 > len(b):
        raise FontInfoError("ファイルが途中で終わっています")
    return struct.unpack_from(">H", b, o)[0]


def _u32(b, o):
    if o + 4 > len(b):
        raise FontInfoError("ファイルが途中で終わっています")
    return struct.unpack_from(">I", b, o)[0]


def _tables(b: bytes, base: int) -> Dict[bytes, tuple]:
    num = _u16(b, base + 4)
    if num == 0 or num > MAX_TABLES:
        raise FontInfoError(f"表の数がおかしいです（{num}）")
    out = {}
    for i in range(num):
        rec = base + 12 + 16 * i
        if rec + 16 > len(b):
            raise FontInfoError("表の一覧が途中で終わっています")
        tag = b[rec:rec + 4]
        off, length = _u32(b, rec + 8), _u32(b, rec + 12)
        if off + length > len(b):
            raise FontInfoError(f"表 {tag!r} の位置が、ファイルの外を指しています")
        out[tag] = (off, length)
    return out


def _decode(platform: int, encoding: int, raw: bytes) -> Optional[str]:
    try:
        if platform in (0, 3) and encoding in (0, 1, 3, 4, 10):
            return raw.decode("utf-16-be")
        if platform == 1 and encoding == 0:
            return raw.decode("mac_roman")
    except UnicodeDecodeError:
        return None
    return None


def _clean(s: str) -> str:
    # 制御文字は表示しない（端末や CSV を壊さないため）
    return "".join(c if c.isprintable() or c in "\n" else " " for c in s).strip()


def _names(b: bytes, off: int, length: int):
    end = off + length
    count, str_off = _u16(b, off + 2), _u16(b, off + 4)
    if count > MAX_NAME_RECORDS:
        raise FontInfoError("名前の数が多すぎます")
    en, ja, other = {}, {}, {}
    for i in range(count):
        rec = off + 6 + 12 * i
        if rec + 12 > end:
            raise FontInfoError("名前の表が途中で終わっています")
        plat, enc, lang, nid, ln, so = struct.unpack_from(">HHHHHH", b, rec)
        key = NAME_IDS.get(nid)
        if key is None:
            continue
        start = off + str_off + so
        if ln > MAX_STRING or start + ln > end:
            continue                                   # おかしな記録は読まない
        s = _decode(plat, enc, b[start:start + ln])
        if s is None:
            continue
        s = _clean(s)
        if plat == 3 and lang == 0x0409:
            en.setdefault(key, s)
        elif plat == 3 and lang == 0x0411:
            ja.setdefault(key, s)
        else:
            other.setdefault(key, s)
    for k, v in other.items():
        en.setdefault(k, v)
    return en, ja


def _face(b: bytes, base: int, index: int) -> FontFace:
    sig = b[base:base + 4]
    if sig == b"OTTO":
        kind = "CFF"
    elif sig in (b"\x00\x01\x00\x00", b"true"):
        kind = "TrueType"
    else:
        raise FontInfoError("TrueType・OpenType のフォントではありません")
    t = _tables(b, base)
    face = FontFace(index, kind)
    if b"name" in t:
        face.names, face.names_ja = _names(b, *t[b"name"])
    if b"OS/2" in t and t[b"OS/2"][1] >= 10:
        face.fs_type = _u16(b, t[b"OS/2"][0] + 8)
    return face


def read_font_bytes(b: bytes) -> List[FontFace]:
    if len(b) > MAX_FONT_BYTES:
        raise FontInfoError(f"ファイルが大きすぎます（上限 {MAX_FONT_BYTES // 1024 // 1024}MB）")
    if len(b) < 12:
        raise FontInfoError("小さすぎて、フォントではありません")
    sig = b[:4]
    if sig in (b"wOFF", b"wOF2"):
        raise FontInfoError("WOFF・WOFF2（Web 用のフォント）は、このツールでは読めません")
    if sig == b"ttcf":
        n = _u32(b, 8)
        if n == 0 or n > MAX_FACES:
            raise FontInfoError(f"集まりの中のフォントの数がおかしいです（{n}）")
        return [_face(b, _u32(b, 12 + 4 * i), i) for i in range(n)]
    return [_face(b, 0, 0)]


def read_font_file(path) -> List[FontFace]:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise FontInfoError("ふつうのファイルではありません（リンクは読みません）")
    if p.stat().st_size > MAX_FONT_BYTES:
        raise FontInfoError(f"ファイルが大きすぎます（上限 {MAX_FONT_BYTES // 1024 // 1024}MB）")
    return read_font_bytes(p.read_bytes())


def fs_type_text(v: Optional[int]) -> str:
    """fsType（埋め込みの許可の印）を、ことばにする。仕様：OpenType の OS/2 の表。

    文書への埋め込みの許可を表す値で、画像に描いてよいかの判定ではない。
    """
    if v is None:
        return "印なし（OS/2 の表がない）"
    usage = v & 0x000F
    base = {0: "インストール可能な埋め込み（0）", 2: "制限あり：持ち主の許可なく埋め込み・変更・交換をしない（2）",
            4: "プレビューと印刷のための埋め込み（4）", 8: "編集できる埋め込み（8）"}.get(usage)
    if base is None or v & 0xFCF0:
        return f"仕様にない値（0x{v:04X}）"
    extra = []
    if v & 0x0100:
        extra.append("サブセット不可")
    if v & 0x0200:
        extra.append("ビットマップだけ埋め込み可")
    return base + ("・" + "・".join(extra) if extra else "")


def license_hint(face: FontFace) -> str:
    """ライセンスの欄の書き方から、手がかりだけを返す。判定ではない。

    欄に文言があったことを示すだけで、使ってよいことの保証ではない。
    条件（単体販売の禁止・Reserved Font Name など）は、配布元のライセンスの文書で読む。
    """
    text = (face.names.get("license", "") + " " + face.names.get("license_url", "")).lower()
    if "open font license" in text or "openfontlicense" in text or "scripts.sil.org/ofl" in text:
        return "SIL Open Font License の記載あり"
    if "apache" in text:
        return "Apache License の記載あり"
    if not text.strip():
        return "ライセンスの欄が空（同梱の文書や配布元で確かめる）"
    return "ライセンスの欄に記載あり（本文を読んで確かめる）"
