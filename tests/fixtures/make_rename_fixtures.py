#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-9（一括リネーム）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- 名前の順と撮影日の順が違う 3 枚の JPEG（撮影日は DateTimeOriginal）。1 枚だけ、作り物の位置情報つき
- 撮影日のない PNG 1 枚
- 別のフォルダ（rename_xmp）に、XMP だけに位置情報がある JPEG・Exif と XMP の両方にある JPEG・XMP に位置情報がある PNG
- 別のフォルダ（rename_thumb）に、Exif のサムネイル（IFD1）の中にだけ位置情報がある JPEG と、
  IPTC（APP13）に地名だけがある JPEG。Pillow はサムネイルを書かないので、Exif は手で組み立てる
- 中身は小さな色の四角で、意味はない

使い方:
    python3 tests/fixtures/make_rename_fixtures.py
"""
import io
import struct
from pathlib import Path

from PIL import Image, PngImagePlugin

HERE = Path(__file__).resolve().parent / "step02" / "rename"
XMP_DIR = HERE.parent / "rename_xmp"
THUMB_DIR = HERE.parent / "rename_thumb"
RIGHTS_DIR = HERE.parent / "rename_rights"      # IPTC に作者・著作権・説明もある写真（XMP にも作者・著作権）
XMP_RIGHTS = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
              '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
              '<dc:creator><rdf:Seq><rdf:li>XMP Example Author</rdf:li></rdf:Seq></dc:creator>'
              '<dc:rights><rdf:Alt><rdf:li xml:lang="x-default">XMP (C) 2026 Example Rights</rdf:li></rdf:Alt></dc:rights>'
              '</rdf:Description></rdf:RDF></x:xmpmeta>')
XMP = ("<?xpacket begin='' id='W5M0MpCehiHzreSzNTczkc9d'?>"
       "<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
       "<rdf:Description rdf:about='' xmlns:exif='http://ns.adobe.com/exif/1.0/'"
       " xmlns:photoshop='http://ns.adobe.com/photoshop/1.0/' xmlns:xmp='http://ns.adobe.com/xap/1.0/'"
       " exif:GPSLatitude='35,0.1234N' xmp:CreatorTool='ExampleTool'>"
       "<exif:GPSLongitude>139,0.5678E</exif:GPSLongitude><photoshop:City>Example City</photoshop:City>"
       "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>")   # 作り物の座標と地名
EXIF_IFD, GPS_IFD = 0x8769, 0x8825
FILES = [  # (名前, 色, 撮影日, 位置情報)
    ("IMG_0012.jpg", (200, 60, 60), "2026:10:03 09:15:00", False),
    ("IMG_0003.jpg", (60, 160, 60), "2026:10:01 18:30:00", True),
    ("IMG_0100.jpg", (60, 60, 200), "2026:10:02 12:00:00", False),
]


def ifd(entries, start, next_off=0):
    """(タグ, 型, 数, 値のバイト列) の一覧から、start に置く一覧のバイト列を作る（リトルエンディアン）。"""
    head = struct.pack("<H", len(entries))
    data_off = start + 2 + len(entries) * 12 + 4
    body, data = b"", b""
    for tag, typ, cnt, val in sorted(entries):
        if len(val) <= 4:
            body += struct.pack("<HHI", tag, typ, cnt) + val.ljust(4, b"\0")
        else:
            body += struct.pack("<HHII", tag, typ, cnt, data_off + len(data))
            data += val + (b"\0" if len(val) % 2 else b"")
    return head + body + struct.pack("<I", next_off) + data


def exif_with_thumb(taken: str, thumb: bytes) -> bytes:
    """IFD0（メーカー・撮影日への入口）・Exif の一覧（撮影日）・IFD1（サムネイル）を持つ TIFF。GPS の欄はない。"""
    asc = lambda t: t.encode() + b"\0"
    make = asc("ExampleCam")
    ifd0_len = 2 + 2 * 12 + 4 + len(make) + (len(make) % 2)
    exif_at = 8 + ifd0_len
    exif_ifd = lambda at: ifd([(0x9003, 2, 20, asc(taken))], at)
    ifd1_at = exif_at + len(exif_ifd(exif_at))
    ifd1_len = 2 + 3 * 12 + 4
    thumb_at = ifd1_at + ifd1_len
    ifd1 = ifd([(0x0103, 3, 1, struct.pack("<H", 6)), (0x0201, 4, 1, struct.pack("<I", thumb_at)),
                (0x0202, 4, 1, struct.pack("<I", len(thumb)))], ifd1_at)
    ifd0 = ifd([(0x010F, 2, len(make), make), (0x8769, 4, 1, struct.pack("<I", exif_at))], 8, ifd1_at)
    return b"II*\0" + struct.pack("<I", 8) + ifd0 + exif_ifd(exif_at) + ifd1 + thumb


def iptc_app13(city: str, extra=()) -> bytes:
    """IPTC の 2:90（市）と、extra の (番号, 文字) を入れた APP13 の区切り（印と長さつき）。"""
    iptc = b"\x1c\x02\x00\x00\x02\x00\x04"
    for num, text in list(extra) + [(0x5a, city)]:
        v = text.encode()
        iptc += b"\x1c\x02" + bytes([num]) + struct.pack(">H", len(v)) + v
    res = b"8BIM" + struct.pack(">H", 0x0404) + b"\0\0" + struct.pack(">I", len(iptc)) + iptc
    res += b"\0" * (len(iptc) % 2)
    body = b"Photoshop 3.0\0" + res
    return b"\xff\xed" + struct.pack(">H", len(body) + 2) + body


def jpeg_with(segments: bytes, color, size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG", quality=90)
    data = buf.getvalue()
    return data[:2] + segments + data[2:]


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    for name, color, taken, gps in FILES:
        exif = Image.Exif()
        exif[271] = "ExampleCam"
        exif[EXIF_IFD] = {0x9003: taken}
        if gps:
            exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}  # 作り物の座標
        Image.new("RGB", (64, 48), color).save(HERE / name, quality=90, exif=exif)
    Image.new("RGB", (48, 64), (240, 200, 60)).save(HERE / "scan.png")
    XMP_DIR.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif[EXIF_IFD] = {0x9003: "2026:10:04 08:00:00"}
    Image.new("RGB", (64, 48), (120, 120, 120)).save(XMP_DIR / "IMG_0200.jpg", quality=90, exif=exif, xmp=XMP.encode())
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}
    Image.new("RGB", (64, 48), (90, 90, 90)).save(XMP_DIR / "IMG_0201.jpg", quality=90, exif=exif, xmp=XMP.encode())
    info = PngImagePlugin.PngInfo()
    info.add_itxt("XML:com.adobe.xmp", XMP, zip=True)
    Image.new("RGB", (48, 48), (200, 200, 240)).save(XMP_DIR / "map.png", pnginfo=info)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # サムネイルの中の作り物の座標
    tb = io.BytesIO()
    Image.new("RGB", (16, 12), (150, 150, 150)).save(tb, "JPEG", quality=80, exif=exif)
    tiff = exif_with_thumb("2026:10:05 10:00:00", tb.getvalue())
    app1 = b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff
    (THUMB_DIR / "IMG_0300.jpg").write_bytes(jpeg_with(app1 + iptc_app13("Example City"), (150, 150, 150)))
    exif2 = Image.Exif()
    exif2[EXIF_IFD] = {0x9003: "2026:10:06 11:00:00"}
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (170, 140, 110)).save(buf, "JPEG", quality=90, exif=exif2)
    d = buf.getvalue()
    (THUMB_DIR / "IMG_0301.jpg").write_bytes(d[:2] + iptc_app13("Example City") + d[2:])
    RIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    exif3 = Image.Exif()
    exif3[EXIF_IFD] = {0x9003: "2026:10:07 12:00:00"}
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (110, 130, 150)).save(buf, "JPEG", quality=90, exif=exif3, xmp=XMP_RIGHTS.encode())
    d = buf.getvalue()
    app13 = iptc_app13("Example City", [(0x50, "Example Author"), (0x74, "(C) 2026 Example Rights"),
                                         (0x78, "Example caption")])   # 2:80 作者・2:116 著作権・2:120 説明
    (RIGHTS_DIR / "IMG_0302.jpg").write_bytes(d[:2] + app13 + d[2:])
    print("作りました:", HERE)


if __name__ == "__main__":
    main()
