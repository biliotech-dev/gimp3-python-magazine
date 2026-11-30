# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""画像ファイルの中の位置情報を、画像を開かずに見つける・消す（core.check）。標準ライブラリだけで動く。

ステップ2-9（一括リネーム）で使う。

見つける（find_location）
- Exif の GPS の欄（JPEG の APP1・PNG の eXIf・WebP の EXIF・TIFF そのもの）があるか（空の欄でも「あり」）
- XMP に緯度か経度（exif:GPSLatitude など）があるか。JPEG の APP1・PNG の iTXt（圧縮も）・WebP の XMP、
  ほかの形式も、先頭 4MB の中の XMP の文字を探す

- IPTC（APP13）に地名（市・地区・県・国）があるか
- Exif のサムネイル（IFD1 の小さな JPEG）の中の Exif の GPS の欄も探す

消す（strip_location）：JPEG だけ
- Exif の GPS の欄：項目と、項目が指す値を 0 で埋め、最初の一覧から GPS の欄を指す項目（0x8825）を外す
- Exif のサムネイル（IFD1）：一覧・値・サムネイルの画像を 0 で埋め、最初の一覧の「次の一覧」を 0 にする
- XMP（APP1）：GPS の項目と、地名（photoshop:City など・Iptc4xmpCore:Location など・Iptc4xmpExt の地名）を空白で埋める
- IPTC（APP13）：区切り（セグメント）ごと外す。地名のほか、説明・作者などの IPTC も消える
- APP1 の中はその場で埋めるので、Exif の中の位置（オフセット）は変わらない。長さが変わるのは、APP13 を外した分だけ
- 撮影日時（DateTimeOriginal など）は消さない
- 消せないもの：メーカー独自の欄（MakerNote）、拡張 XMP、画像そのものに写っているもの
- 拡張 XMP があるとき・形が壊れているとき・消したあとにまだ見つかるとき・JPEG の形が崩れたときは、
  エラーにする（消したつもりを防ぐ）
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path
from typing import List, Optional, Set, Tuple

MAX_HEADER_SCAN = 4 * 1024 * 1024
MAX_XMP_INFLATE = 1024 * 1024
XMP_STD = b"http://ns.adobe.com/xap/1.0/\x00"
XMP_EXT = b"http://ns.adobe.com/xmp/extension/\x00"
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
_XMP_GPS = re.compile(rb"GPS(?:Latitude|Longitude)\s*(?:=|>)")
_PROPS = (rb"(?:exif:GPS[A-Za-z]+|exifEX:GPS[A-Za-z]+|photoshop:(?:City|State|Country)"
          rb"|Iptc4xmpCore:(?:Location|CountryCode)"
          rb"|Iptc4xmpExt:(?:City|CountryName|CountryCode|ProvinceState|Sublocation|WorldRegion|GPS[A-Za-z]+))")
_ATTR = re.compile(rb"(?<=\s)" + _PROPS + rb"\s*=\s*(?:\"[^\"]*\"|'[^']*')")
_ELEM = re.compile(rb"<(" + _PROPS + rb")\b[^>]*?(?:/>|>.*?</\1\s*>)", re.S)


class LocationError(ValueError):
    """位置情報を安全に消せないときのエラー。"""


# ---- Exif（TIFF の形） ----------------------------------------------------------

def _tiff_gps(tiff) -> Optional[Tuple[str, int, int, int, int]]:
    """(バイト順, GPS の欄の位置, 項目の数, 最初の一覧の位置, 指す項目の番号) を返す。なければ None。壊れていれば LocationError。"""
    if len(tiff) < 8 or bytes(tiff[:2]) not in (b"II", b"MM"):
        return None
    e = "<" if bytes(tiff[:2]) == b"II" else ">"
    if struct.unpack(e + "H", bytes(tiff[2:4]))[0] != 42:
        return None
    off = struct.unpack(e + "I", bytes(tiff[4:8]))[0]
    if off < 8 or off + 2 > len(tiff):
        raise LocationError("Exif の形が壊れています")
    count = struct.unpack(e + "H", bytes(tiff[off:off + 2]))[0]
    if count > 1000 or off + 2 + count * 12 > len(tiff):
        raise LocationError("Exif の形が壊れています")
    for i in range(count):
        p = off + 2 + i * 12
        tag = struct.unpack(e + "H", bytes(tiff[p:p + 2]))[0]
        if tag == 0x8825:
            g = struct.unpack(e + "I", bytes(tiff[p + 8:p + 12]))[0]
            if g < 8 or g + 2 > len(tiff):
                raise LocationError("Exif の GPS の欄の位置が壊れています")
            n = struct.unpack(e + "H", bytes(tiff[g:g + 2]))[0]
            if n > 1000 or g + 2 + n * 12 + 4 > len(tiff):
                raise LocationError("Exif の GPS の欄が壊れています")
            return e, g, n, off, i
    return None


def _ifd0(tiff) -> Optional[Tuple[str, int, int]]:
    """(バイト順, 最初の一覧の位置, 項目の数)。TIFF でなければ None。壊れていれば LocationError。"""
    if len(tiff) < 8 or bytes(tiff[:2]) not in (b"II", b"MM"):
        return None
    e = "<" if bytes(tiff[:2]) == b"II" else ">"
    if struct.unpack(e + "H", bytes(tiff[2:4]))[0] != 42:
        return None
    off = struct.unpack(e + "I", bytes(tiff[4:8]))[0]
    if off < 8 or off + 2 > len(tiff):
        raise LocationError("Exif の形が壊れています")
    count = struct.unpack(e + "H", bytes(tiff[off:off + 2]))[0]
    if count > 1000 or off + 2 + count * 12 + 4 > len(tiff):
        raise LocationError("Exif の形が壊れています")
    return e, off, count


def _tiff_thumb(tiff) -> Optional[Tuple[str, int, int, int, int, List[Tuple[int, int]]]]:
    """サムネイルの一覧（IFD1）。(バイト順, 「次の一覧」の欄の位置, IFD1 の位置, 項目の数,
    サムネイルの画像の範囲 (始まり, 長さ) を入れた形で, 値の範囲の一覧) を返す。なければ None。"""
    r = _ifd0(tiff)
    if not r:
        return None
    e, off, count = r
    link = off + 2 + count * 12
    d1 = struct.unpack(e + "I", bytes(tiff[link:link + 4]))[0]
    if d1 == 0:
        return None
    if d1 < 8 or d1 + 2 > len(tiff):
        raise LocationError("Exif のサムネイルの位置が壊れています")
    n = struct.unpack(e + "H", bytes(tiff[d1:d1 + 2]))[0]
    if n > 1000 or d1 + 2 + n * 12 + 4 > len(tiff):
        raise LocationError("Exif のサムネイルの一覧が壊れています")
    tags, ranges = {}, []
    for i in range(n):
        p = d1 + 2 + i * 12
        tag, typ, cnt = struct.unpack(e + "HHI", bytes(tiff[p:p + 8]))
        size = _TYPE_SIZE.get(typ, 1) * cnt
        if size > 4:
            v = struct.unpack(e + "I", bytes(tiff[p + 8:p + 12]))[0]
            if v < 8 or v + size > len(tiff):
                raise LocationError("Exif のサムネイルの値の位置が壊れています")
            ranges.append((v, size))
        elif tag in (0x0201, 0x0202, 0x0111, 0x0117):
            if cnt != 1:
                raise LocationError("サムネイルが分かれて入っているので、安全に消せません")
            fmt = "H" if typ == 3 else "I"
            tags[tag] = struct.unpack(e + fmt, bytes(tiff[p + 8:p + 8 + struct.calcsize(fmt)]))[0]
    for a, b in ((0x0201, 0x0202), (0x0111, 0x0117)):
        if a in tags or b in tags:
            if not (a in tags and b in tags):
                raise LocationError("Exif のサムネイルの位置が壊れています")
            start, length = tags[a], tags[b]
            if start < 8 or start + length > len(tiff):
                raise LocationError("Exif のサムネイルの位置が壊れています")
            ranges.insert(0, (start, length))
    return e, link, d1, n, ranges


def _thumb_jpeg(tiff) -> bytes:
    try:
        r = _tiff_thumb(tiff)
    except LocationError:
        return b""
    if not r or not r[4]:
        return b""
    start, length = r[4][0]
    data = bytes(tiff[start:start + length])
    return data if data[:2] == b"\xff\xd8" else b""


def blank_tiff_thumb(tiff: bytearray) -> bool:
    """サムネイル（IFD1）の一覧・値・画像を 0 で埋め、最初の一覧の「次の一覧」を 0 にする。長さは変えない。"""
    r = _tiff_thumb(tiff)
    if not r:
        return False
    e, link, d1, n, ranges = r
    for v, size in ranges:
        tiff[v:v + size] = bytes(size)
    tiff[d1:d1 + 2 + n * 12 + 4] = bytes(2 + n * 12 + 4)
    tiff[link:link + 4] = bytes(4)
    return True


def tiff_has_gps(tiff) -> bool:
    try:
        r = _tiff_gps(tiff)
    except LocationError:
        return False
    return r is not None      # 空の欄でも「あり」（1-2 の点検と同じく、安全側）


def blank_tiff_gps(tiff: bytearray) -> bool:
    """GPS の欄の項目と値を 0 で埋め、最初の一覧から GPS の欄を指す項目（0x8825）を外す。長さは変えない。"""
    r = _tiff_gps(tiff)
    if not r:
        return False
    e, g, n, off, idx = r
    for i in range(n):
        p = g + 2 + i * 12
        typ, cnt = struct.unpack(e + "HI", bytes(tiff[p + 2:p + 8]))
        size = _TYPE_SIZE.get(typ, 1) * cnt
        if size > 4:
            v = struct.unpack(e + "I", bytes(tiff[p + 8:p + 12]))[0]
            if v < 8 or v + size > len(tiff):
                raise LocationError("Exif の GPS の値の位置が壊れています")
            tiff[v:v + size] = bytes(size)
    tiff[g:g + 2 + n * 12 + 4] = bytes(2 + n * 12 + 4)       # 項目の数・項目・次の欄の位置
    count = struct.unpack(e + "H", bytes(tiff[off:off + 2]))[0]
    start, end = off + 2, off + 2 + count * 12 + 4
    entries = bytes(tiff[start:end])
    rest = entries[:idx * 12] + entries[(idx + 1) * 12:]      # 指す項目を抜き、後ろを 12 バイト詰める
    tiff[start:end] = rest + bytes(12)
    tiff[off:off + 2] = struct.pack(e + "H", count - 1)
    return True


# ---- XMP ------------------------------------------------------------------------

def xmp_has_gps(packet: bytes) -> bool:
    return bool(_XMP_GPS.search(packet))


def blank_xmp(packet: bytearray) -> bool:
    """GPS と地名の項目を、同じ長さの空白にする。消したら True。"""
    hit = False
    for rx in (_ELEM, _ATTR):
        for m in list(rx.finditer(bytes(packet))):
            packet[m.start():m.end()] = b" " * (m.end() - m.start())
            hit = True
    return hit


# ---- IPTC（APP13） ---------------------------------------------------------------

_IPTC_PLACE = {90, 92, 95, 100, 101}       # 2:90 市・2:92 地区・2:95 県・2:100 国コード・2:101 国


def iptc_has_place(body: bytes) -> bool:
    """APP13 の中身に、IPTC の地名の項目（1C 02 xx）があるか。形を細かく読まず、安全側に探す。"""
    if not body.startswith(b"Photoshop 3.0\x00"):
        return False
    for m in re.finditer(rb"\x1c\x02([\x5a\x5c\x5f\x64\x65])", body):
        if m.end() + 2 <= len(body) and struct.unpack(">H", body[m.end():m.end() + 2])[0] > 0:
            return True
    return False


# ---- 形式ごとの読み方 -----------------------------------------------------------

def _jpeg_segments(data: bytes) -> List[Tuple[int, int, int]]:
    """(印, 中身の始まり, 中身の長さ) の一覧。画素のデータ（SOS）の手前まで。"""
    return _jpeg_scan(data)[0]


def _jpeg_scan(data: bytes) -> Tuple[List[Tuple[int, int, int]], int]:
    """(_jpeg_segments の一覧, 最後に止まった位置)。止まった位置が SOS（FF DA）なら、形は保たれている。"""
    if data[:2] != b"\xff\xd8":
        return [], 0
    out, i = [], 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise LocationError("JPEG の形が壊れています")
        m = data[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        if m in (0xDA, 0xD9):
            break
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if length < 2 or i + 2 + length > len(data):
            raise LocationError("JPEG の形が壊れています")
        out.append((m, i + 4, length - 2))
        i += 2 + length
    return out, i


def _png_chunks(data: bytes):
    i = 8
    while i + 12 <= len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        kind = data[i + 4:i + 8]
        if i + 12 + n > len(data):
            break
        yield kind, data[i + 8:i + 8 + n]
        if kind == b"IEND":
            break
        i += 12 + n


def _png_itxt_xmp(body: bytes) -> Optional[bytes]:
    if not body.startswith(b"XML:com.adobe.xmp\x00") or len(body) < 20:
        return None
    flag = body[18]
    rest = body[20:]
    for _ in range(2):                      # 言語の札・訳した札（どちらも \0 で終わる）
        k = rest.find(b"\x00")
        if k < 0:
            return None
        rest = rest[k + 1:]
    if flag:
        d = zlib.decompressobj()
        rest = d.decompress(rest, MAX_XMP_INFLATE)
    return rest


def _webp_chunks(data: bytes):
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return
    i = 12
    while i + 8 <= len(data):
        kind = data[i:i + 4]
        n = struct.unpack("<I", data[i + 4:i + 8])[0]
        yield kind, data[i + 8:i + 8 + n]
        i += 8 + n + (n & 1)


def find_in_bytes(data: bytes) -> Set[str]:
    """位置情報が見つかった場所 {"exif", "xmp"} を返す。"""
    found: Set[str] = set()
    if data[:2] == b"\xff\xd8":
        try:
            segs = _jpeg_segments(data)
        except LocationError:
            segs = []
        for m, s, n in segs:
            body = data[s:s + n]
            if m == 0xE1 and body[:6] == b"Exif\x00\x00":
                if tiff_has_gps(body[6:]):
                    found.add("exif")
                thumb = _thumb_jpeg(body[6:])
                if thumb and b"xmpmeta" not in thumb and "exif" in find_in_bytes(thumb):
                    found.add("exif")              # サムネイルの中の Exif の GPS
            if m == 0xED and iptc_has_place(body):
                found.add("iptc")
            if m == 0xE1 and (body.startswith(XMP_STD) or body.startswith(XMP_EXT)) and xmp_has_gps(body):
                found.add("xmp")
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        for kind, body in _png_chunks(data):
            if kind == b"eXIf" and tiff_has_gps(body):
                found.add("exif")
            if kind == b"iTXt":
                try:
                    x = _png_itxt_xmp(body)
                except zlib.error:
                    x = None
                if x and xmp_has_gps(x):
                    found.add("xmp")
    elif data[:4] == b"RIFF":
        for kind, body in _webp_chunks(data):
            if kind == b"EXIF":
                t = body[6:] if body[:6] == b"Exif\x00\x00" else body
                if tiff_has_gps(t):
                    found.add("exif")
            if kind == b"XMP " and xmp_has_gps(body):
                found.add("xmp")
    elif data[:4] in (b"II*\x00", b"MM\x00*") and tiff_has_gps(data):
        found.add("exif")
    if b"xmpmeta" in data and xmp_has_gps(data):       # ほかの形式・圧縮していない XMP
        found.add("xmp")
    return found


def find_location(path) -> Set[str]:
    """ファイルの先頭 4MB を読んで、位置情報が見つかった場所 {"exif", "xmp"} を返す。"""
    with Path(path).open("rb") as f:
        return find_in_bytes(f.read(MAX_HEADER_SCAN))


def describe(found: Set[str]) -> str:
    return "あり（" + "・".join(n for n in ("Exif", "XMP", "IPTC") if n.lower() in found) + "）" if found else ""


def strip_location(data: bytes) -> bytes:
    """JPEG の位置情報（Exif の GPS・サムネイル・XMP の GPS と地名・IPTC）を消したバイト列を返す。撮影日時は残す。"""
    if data[:2] != b"\xff\xd8":
        raise LocationError("位置情報を消せるのは JPEG だけです（ほかの形式は 1-1 のツールで書き出してください）")
    out = bytearray(data)
    cut = []                                   # 外す APP13 の (始まり, 終わり)。印と長さの 4 バイトも入れる
    for m, s, n in _jpeg_segments(data):
        body = data[s:s + n]
        if m == 0xED:
            cut.append((s - 4, s + n))
        if m != 0xE1:
            continue
        if body[:6] == b"Exif\x00\x00":
            t = bytearray(body[6:])
            a = blank_tiff_gps(t)
            b = blank_tiff_thumb(t)
            if a or b:
                out[s + 6:s + n] = t
        elif body.startswith(XMP_EXT):
            raise LocationError("拡張 XMP があるので、位置情報を安全に消せません（1-1 のツールで書き出してください）")
        elif body.startswith(XMP_STD):
            x = bytearray(body)
            if blank_xmp(x):
                out[s:s + n] = x
    for a, b in reversed(cut):
        del out[a:b]
    result = bytes(out)
    segs, end = _jpeg_scan(result)
    if (len(result) != len(data) - sum(b - a for a, b in cut) or result[end:end + 2] != b"\xff\xda"
            or any(m == 0xED for m, _, _ in segs) or find_in_bytes(result)):
        raise LocationError("位置情報を消しきれませんでした（1-1 のツールで書き出してください）")
    return result
