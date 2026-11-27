# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""画像を開く前に、ファイルの先頭だけを読んで「本当の形式」と「幅・高さ」を調べる。

標準ライブラリだけで動く。GIMP がなくてもテストできる。
目的は、小さなファイルが巨大な画像に化ける「解凍爆弾」を、開く前に断ること（T03）。
拡張子は信じず、中身の先頭の印（マジックナンバー）で形式を決める。
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

MAX_HEADER_SCAN = 4 * 1024 * 1024   # JPEG の印を探すのは先頭 4MB まで


class UnknownImageError(ValueError):
    """形式が分からない・壊れているときのエラー。"""


@dataclass(frozen=True)
class ImageInfo:
    format: str   # "png" "jpeg" "gif" "webp" "bmp" "tiff"
    width: int
    height: int


def _png(f, head):
    if head[12:16] != b"IHDR":
        raise UnknownImageError("PNG の IHDR が見つかりません")
    w, h = struct.unpack(">II", head[16:24])
    return ImageInfo("png", w, h)


def _gif(f, head):
    w, h = struct.unpack("<HH", head[6:10])
    return ImageInfo("gif", w, h)


def _bmp(f, head):
    if len(head) < 26:
        raise UnknownImageError("BMP が短すぎます")
    w, h = struct.unpack("<ii", head[18:26])
    return ImageInfo("bmp", abs(w), abs(h))


def _webp(f, head):
    kind = head[12:16]
    if kind == b"VP8 ":
        w, h = struct.unpack("<HH", head[26:30])
        return ImageInfo("webp", w & 0x3FFF, h & 0x3FFF)
    if kind == b"VP8L":
        b = head[21:25]
        w = 1 + (((b[1] & 0x3F) << 8) | b[0])
        h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
        return ImageInfo("webp", w, h)
    if kind == b"VP8X":
        w = 1 + int.from_bytes(head[24:27], "little")
        h = 1 + int.from_bytes(head[27:30], "little")
        return ImageInfo("webp", w, h)
    raise UnknownImageError("WebP の種類が分かりません")


def _jpeg(f, head):
    f.seek(2)
    read = 2
    while read < MAX_HEADER_SCAN:
        b = f.read(1)
        if not b:
            break
        if b != b"\xff":
            continue
        marker = f.read(1)
        while marker == b"\xff":
            marker = f.read(1)
        if not marker:
            break
        m = marker[0]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            continue
        seg = f.read(2)
        if len(seg) < 2:
            break
        length = struct.unpack(">H", seg)[0]
        if length < 2:
            break
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            data = f.read(5)
            if len(data) < 5:
                break
            h, w = struct.unpack(">HH", data[1:5])
            return ImageInfo("jpeg", w, h)
        f.seek(length - 2, 1)
        read = f.tell()
    raise UnknownImageError("JPEG の大きさの情報が見つかりません")


def _tiff(f, head):
    endian = "<" if head[:2] == b"II" else ">"
    offset = struct.unpack(endian + "I", head[4:8])[0]
    f.seek(offset)
    raw = f.read(2)
    if len(raw) < 2:
        raise UnknownImageError("TIFF の IFD が読めません")
    count = struct.unpack(endian + "H", raw)[0]
    if count > 1000:
        raise UnknownImageError("TIFF の項目が多すぎます")
    w = h = None
    for _ in range(count):
        entry = f.read(12)
        if len(entry) < 12:
            break
        tag, typ = struct.unpack(endian + "HH", entry[:4])
        if typ == 3:      # SHORT
            val = struct.unpack(endian + "H", entry[8:10])[0]
        elif typ == 4:    # LONG
            val = struct.unpack(endian + "I", entry[8:12])[0]
        else:
            continue
        if tag == 256:
            w = val
        elif tag == 257:
            h = val
    if not w or not h:
        raise UnknownImageError("TIFF の幅・高さが見つかりません")
    return ImageInfo("tiff", w, h)


def read_image_info(path) -> ImageInfo:
    """先頭を読んで ImageInfo を返す。分からなければ UnknownImageError。"""
    p = Path(path)
    with p.open("rb") as f:
        head = f.read(64)
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            info = _png(f, head)
        elif head[:6] in (b"GIF87a", b"GIF89a"):
            info = _gif(f, head)
        elif head[:2] == b"BM":
            info = _bmp(f, head)
        elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            info = _webp(f, head)
        elif head[:3] == b"\xff\xd8\xff":
            info = _jpeg(f, head)
        elif head[:4] in (b"II*\x00", b"MM\x00*"):
            info = _tiff(f, head)
        else:
            raise UnknownImageError("対応していない形式か、画像ではないファイルです")
    if info.width <= 0 or info.height <= 0:
        raise UnknownImageError("幅か高さが0です")
    return info


MAX_FRAMES = 64          # アニメーション・ページの数の上限（read_frames）


@dataclass(frozen=True)
class FrameInfo:
    """read_frames の結果。pixels は、全部のコマ・ページの画素数の合計（GIMP はコマごとにレイヤーを作る）。"""
    format: str
    width: int
    height: int
    frames: int
    pixels: int


def _skip_blocks(f):
    """GIF のサブブロック（長さ 1 バイト＋中身）を、長さ 0 まで読みとばす。"""
    while True:
        n = f.read(1)
        if not n:
            raise UnknownImageError("GIF が途中で切れています")
        if n[0] == 0:
            return
        f.seek(n[0], 1)


def _gif_frames(f, info):
    f.seek(10)
    flags = f.read(3)
    if len(flags) < 3:
        raise UnknownImageError("GIF が短すぎます")
    if flags[0] & 0x80:
        f.seek(3 * (2 << (flags[0] & 7)), 1)
    w, h, frames, pixels = info.width, info.height, 0, 0
    while True:
        b = f.read(1)
        if not b or b == b";":
            break
        if b == b"!":
            f.read(1)
            _skip_blocks(f)
        elif b == b",":
            d = f.read(9)
            if len(d) < 9:
                raise UnknownImageError("GIF のコマの情報が切れています")
            x, y, fw, fh, fl = struct.unpack("<HHHHB", d)
            if fl & 0x80:
                f.seek(3 * (2 << (fl & 7)), 1)
            f.read(1)
            _skip_blocks(f)
            frames += 1
            if frames > MAX_FRAMES:
                raise UnknownImageError(f"GIF のコマが多すぎます（{MAX_FRAMES} コマまで）")
            pixels += fw * fh
            w, h = max(w, x + fw), max(h, y + fh)
        else:
            raise UnknownImageError("GIF の中身が分かりません")
    if frames == 0:
        raise UnknownImageError("GIF にコマがありません")
    return FrameInfo("gif", w, h, frames, max(pixels, w * h))


def _tiff_frames(f, head):
    endian = "<" if head[:2] == b"II" else ">"
    offset = struct.unpack(endian + "I", head[4:8])[0]
    seen, frames, pixels, mw, mh = set(), 0, 0, 0, 0
    while offset:
        if offset in seen:
            raise UnknownImageError("TIFF のページのつながりが輪になっています")
        seen.add(offset)
        frames += 1
        if frames > MAX_FRAMES:
            raise UnknownImageError(f"TIFF のページが多すぎます（{MAX_FRAMES} ページまで）")
        f.seek(offset)
        raw = f.read(2)
        if len(raw) < 2:
            raise UnknownImageError("TIFF の IFD が読めません")
        count = struct.unpack(endian + "H", raw)[0]
        if count > 1000:
            raise UnknownImageError("TIFF の項目が多すぎます")
        w = h = None
        for _ in range(count):
            entry = f.read(12)
            if len(entry) < 12:
                raise UnknownImageError("TIFF の IFD が切れています")
            tag, typ = struct.unpack(endian + "HH", entry[:4])
            if typ == 3:
                val = struct.unpack(endian + "H", entry[8:10])[0]
            elif typ == 4:
                val = struct.unpack(endian + "I", entry[8:12])[0]
            else:
                continue
            if tag == 256:
                w = val
            elif tag == 257:
                h = val
        if not w or not h:
            raise UnknownImageError("TIFF の幅・高さが見つかりません")
        pixels += w * h
        mw, mh = max(mw, w), max(mh, h)
        nxt = f.read(4)
        offset = struct.unpack(endian + "I", nxt)[0] if len(nxt) == 4 else 0
    return FrameInfo("tiff", mw, mh, frames, pixels)


def _webp_frames(f, info):
    f.seek(12)
    frames = 0
    while True:
        hd = f.read(8)
        if len(hd) < 8:
            break
        kind, size = hd[:4], struct.unpack("<I", hd[4:])[0]
        if kind == b"ANMF":
            frames += 1
            if frames > MAX_FRAMES:
                raise UnknownImageError(f"WebP のコマが多すぎます（{MAX_FRAMES} コマまで）")
        f.seek(size + (size & 1), 1)
    frames = max(frames, 1)
    return FrameInfo("webp", info.width, info.height, frames, info.width * info.height * frames)


def read_frames(path) -> FrameInfo:
    """画像を開く前に、先頭（と、コマ・ページの見出し）だけを読んで、縦横・コマ数・画素数の合計を返す。

    PNG は IHDR、JPEG は SOF、WebP は VP8 / VP8L / VP8X（と ANMF の数）、GIF は画面とコマの見出し、
    TIFF は全部のページの IFD、BMP は見出し。分からない・読めないときは UnknownImageError（ステップ3-24）。
    """
    p = Path(path)
    info = read_image_info(p)
    with p.open("rb") as f:
        head = f.read(64)
        if info.format == "png":
            if len(head) < 33 or head[8:12] != b"\x00\x00\x00\x0d":
                raise UnknownImageError("PNG の IHDR の長さがおかしいです")
        elif info.format == "webp" and head[12:16] == b"VP8 " and head[23:26] != b"\x9d\x01\x2a":
            raise UnknownImageError("WebP（VP8）の印がありません")
        if info.format == "gif":
            return _gif_frames(f, info)
        if info.format == "tiff":
            return _tiff_frames(f, head)
        if info.format == "webp" and head[12:16] == b"VP8X":
            return _webp_frames(f, info)
    return FrameInfo(info.format, info.width, info.height, 1, info.width * info.height)


def _exif_orientation(tiff: bytes) -> int:
    """Exif（TIFF の形）の最初の項目の一覧から、向き（0x0112）を読む。なければ 1。"""
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return 1
    e = "<" if tiff[:2] == b"II" else ">"
    if struct.unpack(e + "H", tiff[2:4])[0] != 42:
        return 1
    off = struct.unpack(e + "I", tiff[4:8])[0]
    if off + 2 > len(tiff):
        return 1
    count = struct.unpack(e + "H", tiff[off:off + 2])[0]
    for i in range(min(count, 1000)):
        p = off + 2 + i * 12
        if p + 12 > len(tiff):
            break
        tag, typ = struct.unpack(e + "HH", tiff[p:p + 4])
        if tag == 0x0112 and typ == 3:
            v = struct.unpack(e + "H", tiff[p + 8:p + 10])[0]
            return v if 1 <= v <= 8 else 1
    return 1


def _jpeg_exif(path) -> Optional[bytes]:
    """JPEG の APP1 にある Exif（TIFF の形）を、先頭だけ読んで返す。なければ None。画像は開かない。"""
    p = Path(path)
    with p.open("rb") as f:
        if f.read(2) != b"\xff\xd8":
            return None
        while f.tell() < MAX_HEADER_SCAN:
            b = f.read(1)
            if not b:
                return None
            if b != b"\xff":
                continue
            marker = f.read(1)
            while marker == b"\xff":
                marker = f.read(1)
            if not marker:
                return None
            m = marker[0]
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                continue
            if m in (0xDA, 0xD9):          # 画素のデータが始まったら、もう Exif はない
                return None
            seg = f.read(2)
            if len(seg) < 2:
                return None
            length = struct.unpack(">H", seg)[0]
            if length < 2:
                return None
            if m == 0xE1:
                data = f.read(length - 2)
                if data[:6] == b"Exif\x00\x00":
                    return data[6:]
                continue
            f.seek(length - 2, 1)
    return None


def read_orientation(path) -> int:
    """JPEG の Exif にある「向き」の情報（1〜8）を、先頭だけ読んで返す。分からなければ 1（そのまま）。

    ステップ2-3 の試し運転で使う。画像は開かない。JPEG 以外は 1 を返す。
    """
    tiff = _jpeg_exif(path)
    return _exif_orientation(tiff) if tiff else 1


def _ifd_entries(tiff: bytes, off: int):
    """TIFF の項目の一覧（off の位置）から {タグ: (型, 数, 値の 4 バイト)} を返す。壊れていれば {}。"""
    e = "<" if tiff[:2] == b"II" else ">"
    out = {}
    if off <= 0 or off + 2 > len(tiff):
        return out
    count = struct.unpack(e + "H", tiff[off:off + 2])[0]
    for i in range(min(count, 1000)):
        p = off + 2 + i * 12
        if p + 12 > len(tiff):
            break
        tag, typ, n = struct.unpack(e + "HHI", tiff[p:p + 8])
        out[tag] = (typ, n, tiff[p + 8:p + 12])
    return out


_DATE = re.compile(r"(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})")


def _ascii(tiff: bytes, entry) -> Optional[str]:
    e = "<" if tiff[:2] == b"II" else ">"
    typ, n, raw = entry
    if typ != 2 or n == 0 or n > 64:
        return None
    if n <= 4:
        b = raw[:n]
    else:
        off = struct.unpack(e + "I", raw)[0]
        if off + n > len(tiff):
            return None
        b = tiff[off:off + n]
    return b.split(b"\x00")[0].decode("ascii", "replace")


def read_exif_basics(path) -> dict:
    """JPEG の Exif から、撮影日（YYYY-MM-DD と HHMMSS）と、位置情報の欄があるかを読む。

    撮影日は DateTimeOriginal（0x9003）、なければ DateTime（0x0132）。読めなければ None。
    ステップ2-9（一括リネーム）で使う。画像は開かない。JPEG 以外は {"date": None, "time": None, "gps": False}。
    """
    out = {"date": None, "time": None, "gps": False}
    tiff = _jpeg_exif(path)
    if not tiff or len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return out
    e = "<" if tiff[:2] == b"II" else ">"
    if struct.unpack(e + "H", tiff[2:4])[0] != 42:
        return out
    ifd0 = _ifd_entries(tiff, struct.unpack(e + "I", tiff[4:8])[0])
    out["gps"] = 0x8825 in ifd0
    text = None
    if 0x8769 in ifd0:
        sub = _ifd_entries(tiff, struct.unpack(e + "I", ifd0[0x8769][2])[0])
        if 0x9003 in sub:
            text = _ascii(tiff, sub[0x9003])
    if text is None and 0x0132 in ifd0:
        text = _ascii(tiff, ifd0[0x0132])
    m = _DATE.fullmatch(text or "")
    if m and m.group(1) != "0000":
        y, mo, d, hh, mi, ss = m.groups()
        out["date"] = f"{y}-{mo}-{d}"
        out["time"] = f"{hh}{mi}{ss}"
    return out


def oriented_size(width: int, height: int, orientation: int):
    """向きの情報どおりに回したあとの (幅, 高さ)。5〜8 は縦横が入れ替わる。"""
    return (height, width) if orientation in (5, 6, 7, 8) else (width, height)


@dataclass(frozen=True)
class Layout:
    """read_layout の結果。GIMP が 1 画素に使う数の目安（チャンネル数 × 1 チャンネルのバイト数）。"""
    channels: int
    bytes_per_channel: int
    kind: str = ""                                      # 決まった名前（色の表など）。空なら channels から決める

    @property
    def bytes_per_pixel(self) -> int:
        return self.channels * self.bytes_per_channel

    def label(self) -> str:
        kind = self.kind or {1: "グレー", 2: "グレー＋透明", 3: "RGB", 4: "RGBA"}.get(self.channels, f"{self.channels} チャンネル")
        return f"{self.bytes_per_channel * 8} ビット {kind}"


_PNG_CHANNELS = {0: 1, 2: 3, 3: 2, 4: 2, 6: 4}      # 色の表（3）は、番号と透明で 2 とみなす


def _jpeg_sof(f):
    """JPEG の SOF から (精度のビット数, 成分の数)。見つからなければ None。"""
    if f.read(2) != b"\xff\xd8":
        return None
    while f.tell() < MAX_HEADER_SCAN:
        b = f.read(1)
        if not b:
            return None
        if b != b"\xff":
            continue
        marker = f.read(1)
        while marker == b"\xff":
            marker = f.read(1)
        if not marker:
            return None
        m = marker[0]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            continue
        if m in (0xDA, 0xD9):
            return None
        seg = f.read(2)
        if len(seg) < 2:
            return None
        length = struct.unpack(">H", seg)[0]
        if length < 2:
            return None
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            body = f.read(6)
            if len(body) < 6:
                return None
            return body[0], body[5]
        f.seek(length - 2, 1)
    return None


def _tiff_layout(f, head):
    """TIFF の最初のページの BitsPerSample（258）と SamplesPerPixel（277）。"""
    e = "<" if head[:2] == b"II" else ">"
    off = struct.unpack(e + "I", head[4:8])[0]
    f.seek(off)
    raw = f.read(2)
    if len(raw) < 2:
        return None
    bits, spp = 1, 1
    for _ in range(min(struct.unpack(e + "H", raw)[0], 1000)):
        entry = f.read(12)
        if len(entry) < 12:
            return None
        tag, typ, n = struct.unpack(e + "HHI", entry[:8])
        if typ != 3:
            continue
        if tag == 277:
            spp = struct.unpack(e + "H", entry[8:10])[0]
        elif tag == 258:
            if n <= 2:
                bits = struct.unpack(e + "H", entry[8:10])[0]
            else:
                where = f.tell()
                f.seek(struct.unpack(e + "I", entry[8:12])[0])
                v = f.read(2)
                f.seek(where)
                if len(v) < 2:
                    return None
                bits = struct.unpack(e + "H", v)[0]
    return bits, spp


def read_layout(path) -> Layout:
    """画像を開く前に、見出しから「1 画素に何チャンネル・何バイトか」を読む（ステップ3-24 のメモリの目安）。

    PNG は IHDR のビットの深さと色の型、JPEG は SOF の精度と成分の数、TIFF は最初のページの
    BitsPerSample と SamplesPerPixel。WebP・BMP は 8 ビット RGBA、GIF と色の表の PNG は「番号＋透明」の 2 チャンネルとみなす。
    TIFF のページごとの合計は estimate_bytes() で数える。
    分からないときは、多めに 16 ビット RGBA とみなす。"""
    p = Path(path)
    info = read_image_info(p)
    with p.open("rb") as f:
        head = f.read(64)
        if info.format == "png" and len(head) >= 26:
            depth, color = head[24], head[25]
            return Layout(_PNG_CHANNELS.get(color, 4), 2 if depth == 16 else 1, "色の表" if color == 3 else "")
        if info.format == "jpeg":
            f.seek(0)
            sof = _jpeg_sof(f)
            if sof:
                return Layout(max(1, min(sof[1], 4)), 2 if sof[0] > 8 else 1)
        elif info.format == "tiff":
            tl = _tiff_layout(f, head)
            if tl:
                bits, spp = tl
                return Layout(max(1, min(spp, 8)), max(1, min(8, (bits + 7) // 8)))
        elif info.format == "gif":
            return Layout(2, 1, "色の表")
        elif info.format in ("webp", "bmp"):
            return Layout(4, 1)
    return Layout(4, 2)


def _tiff_page_bytes(f, head) -> int:
    """TIFF の全部のページを、ページごとの 幅×高さ×SamplesPerPixel×(BitsPerSample のバイト) で足す（K3）。"""
    e = "<" if head[:2] == b"II" else ">"
    offset = struct.unpack(e + "I", head[4:8])[0]
    seen, total = set(), 0
    while offset:
        if offset in seen or len(seen) >= MAX_FRAMES:
            raise UnknownImageError("TIFF のページのつながりが読めません")
        seen.add(offset)
        f.seek(offset)
        raw = f.read(2)
        if len(raw) < 2:
            raise UnknownImageError("TIFF の IFD が読めません")
        count = struct.unpack(e + "H", raw)[0]
        if count > 1000:
            raise UnknownImageError("TIFF の項目が多すぎます")
        entries = f.read(12 * count)
        if len(entries) < 12 * count:
            raise UnknownImageError("TIFF の IFD が切れています")
        nxt = f.read(4)
        w = h = None
        bits, spp = 1, 1
        for i in range(count):
            entry = entries[12 * i:12 * i + 12]
            tag, typ, n = struct.unpack(e + "HHI", entry[:8])
            if typ == 3:
                val = struct.unpack(e + "H", entry[8:10])[0]
            elif typ == 4:
                val = struct.unpack(e + "I", entry[8:12])[0]
            else:
                continue
            if tag == 256:
                w = val
            elif tag == 257:
                h = val
            elif tag == 277:
                spp = val
            elif tag == 258:
                if typ == 3 and n > 2:                  # 値がほかの場所にある（チャンネルごとの数の 1 つ目を読む）
                    f.seek(struct.unpack(e + "I", entry[8:12])[0])
                    v = f.read(2)
                    if len(v) < 2:
                        raise UnknownImageError("TIFF の BitsPerSample が読めません")
                    val = struct.unpack(e + "H", v)[0]
                bits = val
        if not w or not h:
            raise UnknownImageError("TIFF の幅・高さが見つかりません")
        total += w * h * max(1, min(spp, 8)) * max(1, min(8, (bits + 7) // 8))
        offset = struct.unpack(e + "I", nxt)[0] if len(nxt) == 4 else 0
    return total


def estimate_bytes(path, frames: "FrameInfo" = None) -> int:
    """GIMP が読んだときの画素のデータの目安（バイト）。TIFF はページごとに数えて足し、ほかは 画素数×1 画素のバイト数。"""
    p = Path(path)
    fi = frames or read_frames(p)
    if fi.format == "tiff":
        with p.open("rb") as f:
            head = f.read(8)
            return _tiff_page_bytes(f, head)
    return fi.pixels * read_layout(p).bytes_per_pixel
