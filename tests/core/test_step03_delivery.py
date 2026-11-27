# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-64 納品の仕様チェックの部品のテスト（GIMP なしで動く）。AI は使わない
import json
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import delivery as D  # noqa: E402

A98 = Path("/usr/share/color/icc/ghostscript/a98.icc")
SPEC = {"pattern": "item_###_{main|sub1}.{jpg|png}", "formats": ["jpeg", "png"], "width": 1200, "height": 1200,
        "color": ["rgb"], "profile": "sRGB", "alpha": False}


def chunk(t, body):
    return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body))


def png(w=1200, h=1200, ctype=2, extra=b""):
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(b"\x00" * 10)) + chunk(b"IEND", b""))


def jpeg(w, h, comps, icc=b"", jfif_dpi=None):
    out = b"\xff\xd8"
    if jfif_dpi:
        seg = b"JFIF\x00\x01\x01\x01" + struct.pack(">HH", jfif_dpi, jfif_dpi) + b"\x00\x00"
        out += b"\xff\xe0" + struct.pack(">H", len(seg) + 2) + seg
    if icc:
        seg = b"ICC_PROFILE\x00\x01\x01" + icc
        out += b"\xff\xe2" + struct.pack(">H", len(seg) + 2) + seg
    sof = struct.pack(">BHHB", 8, h, w, comps) + b"\x01\x11\x00" * comps
    return out + b"\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof + b"\xff\xd9"


class TestDelivery(unittest.TestCase):
    def test_pattern(self):
        r = D.pattern_regex("item_###_{main|sub1}.{jpg|png}")
        self.assertTrue(r.fullmatch("item_001_main.jpg"))
        for bad in ("item_００１_main.jpg", "item_001_main.png.jpg", "Item_001_main.jpg", "item_001_main.jpg\n", "item_01_main.jpg"):
            self.assertIsNone(r.fullmatch(bad), bad)
        self.assertTrue(D.naive_name_ok("item_００１_main.jpg", r"item_\d{3}_(main|sub\d)\.(jpg|png)"))
        self.assertTrue(D.pattern_regex("@@-*").fullmatch("ab-X_9"))
        for bad in (r"item_\d+", "(a+)+$", "a|b", "a?", "", "x" * 121, "商品_###", "* * *", "{a|(b)}", "a b"):
            with self.assertRaises(D.SpecError, msg=bad):
                D.pattern_regex(bad)
        t = time.perf_counter()                   # * が 2 つでも、長い名前ですぐ終わる
        D.pattern_regex("*_*.jpg").fullmatch("a" * 50000 + ".png")
        self.assertLess(time.perf_counter() - t, 1.0)

    def test_spec(self):
        s = D.parse_spec(json.dumps(SPEC))
        self.assertEqual(s["width"], (1200.0, 1200.0))
        for bad in ('{"pattern": "a", "formats": ["jpeg"], "size": 1}', '{"pattern": "a", "formats": ["jpeg"], "formats": ["png"]}',
                    '{"pattern": "a", "formats": ["heic"]}', '{"pattern": "a", "formats": ["jpeg"], "width": [10, 5]}',
                    '{"pattern": "a", "formats": ["jpeg"], "width": NaN}', '{"pattern": "a", "formats": ["jpeg"], "alpha": "no"}',
                    '{"pattern": "a", "formats": ["jpeg"], "width": true}', '{"formats": ["jpeg"]}', "[1]",
                    '{"pattern": "a", "formats": ["jpeg"], "name": "' + "x" * 70000 + '"}'):
            with self.assertRaises(D.SpecError, msg=bad[:60]):
                D.parse_spec(bad)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_bytes(json.dumps({"name": "冬", **SPEC}, ensure_ascii=False).encode("cp932"))
            with self.assertRaises(D.SpecError):
                D.read_spec(p)

    def test_headers(self):
        icc = A98.read_bytes() if A98.is_file() else None
        i = D._png(png(extra=chunk(b"pHYs", struct.pack(">IIB", 11811, 11811, 1)) + chunk(b"tRNS", b"\x00\x00")), 100)
        self.assertEqual((i.width, i.color, i.alpha, i.ppi), (1200, "rgb", True, 300.0))
        self.assertEqual(D._png(png(extra=chunk(b"sRGB", b"\x00")), 1).profile, "sRGB")
        j = D._jpeg(jpeg(800, 600, 4, jfif_dpi=350), 1)
        self.assertEqual((j.width, j.height, j.color, j.ppi), (800, 600, "cmyk", 350.0))
        self.assertEqual(D._jpeg(jpeg(10, 10, 1), 1).color, "gray")
        if icc:
            self.assertEqual(D.icc_name(icc), "Artifex Software A98 ICC Profile")
            self.assertIn("A98", D._jpeg(jpeg(10, 10, 3, icc=icc), 1).profile)
            self.assertIn("A98", D._png(png(extra=chunk(b"iCCP", b"a98\x00\x00" + zlib.compress(icc))), 1).profile)
        for name in (b"GIF89a", b"RIFF\x00\x00\x00\x00WEBP", b"II*\x00", b"BM"):
            self.assertNotEqual(D.sniff(name + b"\x00" * 16), "?")
        self.assertEqual(D.sniff(b"<svg"), "?")
        self.assertEqual(D.naive_format("a.PNG"), "png")

    def test_broken_and_bombs(self):
        bomb = chunk(b"iCCP", b"x\x00\x00" + zlib.compress(b"\x00" * 50_000_000, 9))
        self.assertLess(len(bomb), 100_000)
        with self.assertRaises(D.SpecError):
            D._png(png(extra=bomb), 1)
        self.assertIsNone(D.icc_name(b"\x00" * 131))
        self.assertIsNone(D.icc_name(b"\x00" * 128 + struct.pack(">I", 5)))                  # タグの表が途中で切れている
        self.assertIsNone(D.icc_name(b"\x00" * 128 + struct.pack(">I", 100000)))             # タグの数がありえない
        bad = b"\x00" * 128 + struct.pack(">I", 1) + struct.pack(">4sII", b"desc", 140, 99999)
        self.assertIsNone(D.icc_name(bad + b"\x00" * 20))                                     # 長さがファイルの外
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.jpg"
            p.write_bytes(b"\xff\xd8\xff\xe0\x00")
            with self.assertRaises(D.SpecError):
                D.read_info(p)
            p.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
            with self.assertRaises(D.SpecError):
                D.read_info(p)

    def test_folder_and_report(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "item_001_main.png").write_bytes(png(extra=chunk(b"sRGB", b"\x00")))
            (d / "item_002_main.jpg").write_bytes(png())
            (d / "=cmd.png").write_bytes(png(ctype=6))
            (d / ".hidden.png").write_bytes(png())
            (d / "sub").mkdir()
            (d / "link.png").symlink_to(d / "item_001_main.png")
            names = D.list_files(d)
            self.assertEqual(names, ["=cmd.png", "item_001_main.png", "item_002_main.jpg"])
            spec = D.parse_spec(json.dumps(dict(SPEC, count=[1, 2])))
            rows = [D.check_file(n, D.read_info(d / n), spec) for n in names]
            self.assertEqual([bool(r.marks) for r in rows], [True, False, True])
            self.assertIn("拡張子と中身がちがう（中身は png）", rows[2].marks)
            lines = D.describe(rows, spec)
            self.assertIn("× ファイルの数が 3 個（1〜2 個）", lines)
            csv_text = D.report_csv(D.report_rows(rows))
            self.assertIn("\r\n'=cmd.png,×", csv_text)
            self.assertEqual(D.short("a\u202egnp.exe"), "a?gnp.exe")
            gif = D.check_file("item_003_main.png", D.Info("gif", 0, 0, "?", False, 0, None, None, 10), spec)
            self.assertTrue(any("gif" in m for m in gif.marks))
            self.assertIn("読めない", D.check_file("item_004_main.png", None, spec).marks)


if __name__ == "__main__":
    unittest.main()
