# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-9 の共通部品（gpm_core.rename と imageinfo.read_exif_basics）のテスト（GIMP なしで動く）。"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import imageinfo, rename  # noqa: E402
from gpm_core.rename import Item, RenameError  # noqa: E402

FIX = REPO / "tests" / "fixtures" / "step02" / "rename"


def items():
    return [Item("IMG_0012.jpg", "2026-10-03", "091500", False),
            Item("IMG_0003.jpg", "2026-10-01", "183000", True),
            Item("IMG_0100.jpg", "2026-10-02", "120000", False)]


class TestTemplate(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(rename.parse_template("shop_{date}_{n:3}"),
                         [("text", "shop_"), ("date", None), ("text", "_"), ("n", 3)])

    def test_bad(self):
        for t in ["", "{x}", "{date:3}", "{n:9}", "{n", "a}{n}", "{date}", "a" * 81, "{n}\u202e"]:
            with self.subTest(t=t), self.assertRaises(RenameError):
                rename.parse_template(t)


class TestPlan(unittest.TestCase):
    def test_name_order(self):
        rows, ok = rename.make_plan(items(), "photo_{n:3}")
        self.assertTrue(ok)
        self.assertEqual([(r.src, r.new) for r in rows],
                         [("IMG_0003.jpg", "photo_001.jpg"), ("IMG_0012.jpg", "photo_002.jpg"),
                          ("IMG_0100.jpg", "photo_003.jpg")])

    def test_date_order(self):
        rows, ok = rename.make_plan(items() + [Item("scan.PNG", None, None, False)], "{n:2}_{name}", 1, "date")
        self.assertEqual([r.new for r in rows],
                         ["01_IMG_0003.jpg", "02_IMG_0100.jpg", "03_IMG_0012.jpg", "04_scan.png"])
        self.assertTrue(ok)
        self.assertIn("位置情報あり", rename.describe_row(rows[0]))

    def test_no_date_stops(self):
        rows, ok = rename.make_plan(items() + [Item("scan.png", None, None, False)], "{date}_{n}")
        self.assertFalse(ok)
        self.assertEqual(rows[-1].reason, "撮影日の情報がありません")

    def test_same_name_stops(self):
        its = [Item("a.jpg", None, None, False), Item("A.JPG", None, None, False), Item("b.jpg", None, None, False)]
        rows, ok = rename.make_plan(its, "{name}")
        self.assertFalse(ok)
        self.assertEqual(sum(1 for r in rows if "同じ名前" in r.reason), 2)

    def test_unsafe_name(self):
        for t, src in [("{n}.", "README"), ("{n}:{name}", "x.jpg"), ("{name}", "CON.jpg"), ("{name}", "a|b.jpg")]:
            with self.subTest(t=t, src=src):
                rows, ok = rename.make_plan([Item(src, None, None, False)], t)
                self.assertFalse(ok)
                self.assertIsNone(rows[0].new)

    def test_start(self):
        rows, _ = rename.make_plan(items(), "{n:4}", 98)
        self.assertEqual([r.new for r in rows], ["0098.jpg", "0099.jpg", "0100.jpg"])
        for bad in (-1, 100000, True, 1.5):
            with self.subTest(bad=bad), self.assertRaises(RenameError):
                rename.make_plan(items(), "{n}", bad)


class TestCodes(unittest.TestCase):
    def test_codes(self):
        codes = rename.load_codes_text("\ufeff元のファイル,コード\nIMG_0003.jpg,A-001\nimg_0012.JPG,B_2\n\n")
        rows, ok = rename.make_plan(items(), "{code}_{n}", 1, "name", codes)
        self.assertFalse(ok)
        self.assertEqual([r.new for r in rows], ["A-001_1.jpg", "B_2_2.jpg", None])
        self.assertIn("CSV に、このファイルがありません", rows[2].reason)

    def test_code_needs_csv(self):
        with self.assertRaises(RenameError):
            rename.make_plan(items(), "{code}")

    def test_bad_codes(self):
        for text in ["file,code\na.jpg,1", "元のファイル,コード\na.jpg,../x", "元のファイル,コード\na.jpg,=1+1",
                     "元のファイル,コード\na.jpg,1\nA.JPG,2", "元のファイル,コード\na.jpg,1,2",
                     "元のファイル,コード\n" + "a,1\n" * 30000]:
            with self.subTest(text=text[:30]), self.assertRaises(RenameError):
                rename.load_codes_text(text)


class TestExifBasics(unittest.TestCase):
    def test_fixtures(self):
        self.assertEqual(imageinfo.read_exif_basics(FIX / "IMG_0003.jpg"),
                         {"date": "2026-10-01", "time": "183000", "gps": True})
        self.assertEqual(imageinfo.read_exif_basics(FIX / "IMG_0012.jpg"),
                         {"date": "2026-10-03", "time": "091500", "gps": False})
        self.assertEqual(imageinfo.read_exif_basics(FIX / "scan.png"), {"date": None, "time": None, "gps": False})

    def test_orientation_still_works(self):
        self.assertEqual(imageinfo.read_orientation(REPO / "tests" / "fixtures" / "step01" / "rotated.jpg"), 6)

    def _jpeg(self, tiff):
        app1 = b"Exif\x00\x00" + tiff
        return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xd9"

    def _write(self, data):
        d = tempfile.mkdtemp()
        p = Path(d) / "t.jpg"
        p.write_bytes(data)
        return p

    def test_big_endian_datetime_fallback(self):
        text = b"2025:01:02 03:04:05\x00"
        ifd = struct.pack(">H", 1) + struct.pack(">HHII", 0x0132, 2, len(text), 26) + struct.pack(">I", 0)
        tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + ifd + text
        self.assertEqual(imageinfo.read_exif_basics(self._write(self._jpeg(tiff))),
                         {"date": "2025-01-02", "time": "030405", "gps": False})

    def test_broken(self):
        for tiff in [b"II*\x00\xff\xff\xff\xff", b"XX", b"II\x2b\x00\x08\x00\x00\x00",
                     b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1) + struct.pack("<HHII", 0x0132, 2, 20, 9999),
                     b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1) + struct.pack("<HHI", 0x0132, 2, 4) + b"0000"]:
            with self.subTest(tiff=tiff[:12]):
                self.assertIsNone(imageinfo.read_exif_basics(self._write(self._jpeg(tiff)))["date"])


if __name__ == "__main__":
    unittest.main()


from gpm_core import location  # noqa: E402
from gpm_core.rename import Row  # noqa: E402

XFIX = REPO / "tests" / "fixtures" / "step02" / "rename_xmp"


class TestTaken(unittest.TestCase):
    def test_nfc_casefold(self):
        nfd = "\u30ab\u3099.jpg"          # 「ガ」を カ＋濁点 で組み立てた名前
        rows = [Row("a.jpg", "\u30ac.JPG", "", False), Row("b.jpg", "b.jpg", "", False)]
        self.assertFalse(rename.mark_taken(rows, [nfd]))
        self.assertIn("同じ名前のファイルがもうあります", rows[0].reason)
        self.assertEqual(rows[1].reason, "")
        self.assertEqual(rename.same_key(nfd), rename.same_key("\u30ac.jpg"))


class TestCopyAll(unittest.TestCase):
    def setUp(self):
        self.src = Path(tempfile.mkdtemp())
        self.dst = Path(tempfile.mkdtemp())
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            (self.src / n).write_bytes(n.encode() * 10)
        self.rows = [Row("a.jpg", "1.jpg", "", False), Row("b.jpg", "2.jpg", "", False), Row("c.jpg", "3.jpg", "", False)]

    def test_ok(self):
        self.assertEqual(rename.copy_all(self.src, self.dst, self.rows), 3)
        self.assertEqual((self.dst / "2.jpg").read_bytes(), b"b.jpg" * 10)

    def test_source_gone_rolls_back(self):
        (self.src / "c.jpg").unlink()
        (self.dst / "keep.txt").write_text("前からある")
        with self.assertRaises(rename.CopyError) as cm:
            rename.copy_all(self.src, self.dst, self.rows)
        self.assertIn("3 個のファイルを消して", str(cm.exception))
        self.assertEqual(sorted(p.name for p in self.dst.iterdir()), ["keep.txt"])

    def test_write_fails_midway(self):
        calls = []

        def write(src, fout, strip):
            calls.append(src.name)
            if len(calls) == 2:
                fout.write(b"half")
                raise OSError("ディスクがいっぱい（テスト）")
            fout.write(src.read_bytes())

        with self.assertRaises(rename.CopyError):
            rename.copy_all(self.src, self.dst, self.rows, write=write)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_existing_name_not_deleted(self):
        (self.dst / "2.jpg").write_text("ほかの人のファイル")
        with self.assertRaises(rename.CopyError):
            rename.copy_all(self.src, self.dst, self.rows)
        self.assertEqual(sorted(p.name for p in self.dst.iterdir()), ["2.jpg"])
        self.assertEqual((self.dst / "2.jpg").read_text(), "ほかの人のファイル")

    def test_replaced_file_is_kept(self):
        def write(src, fout, strip):
            fout.write(b"x")
            if src.name == "b.jpg":           # 1 つめを、ほかの処理が置きかえたことにする
                (self.dst / "1.jpg").unlink()
                (self.dst / "1.jpg").write_text("置きかえ")
                raise OSError("テスト")

        with self.assertRaises(rename.CopyError) as cm:
            rename.copy_all(self.src, self.dst, self.rows, write=write)
        self.assertIn("1.jpg", str(cm.exception))
        self.assertEqual(sorted(p.name for p in self.dst.iterdir()), ["1.jpg"])


TFIX = REPO / "tests" / "fixtures" / "step02" / "rename_thumb"


class TestLocation(unittest.TestCase):
    def test_find(self):
        self.assertEqual(location.find_location(FIX / "IMG_0003.jpg"), {"exif"})
        self.assertEqual(location.find_location(FIX / "IMG_0012.jpg"), set())
        self.assertEqual(location.find_location(XFIX / "IMG_0200.jpg"), {"xmp"})
        self.assertEqual(location.find_location(XFIX / "IMG_0201.jpg"), {"exif", "xmp"})
        self.assertEqual(location.find_location(XFIX / "map.png"), {"xmp"})      # iTXt（圧縮）
        self.assertEqual(location.describe({"exif", "xmp"}), "あり（Exif・XMP）")

    def test_strip(self):
        for p in (FIX / "IMG_0003.jpg", XFIX / "IMG_0200.jpg", XFIX / "IMG_0201.jpg"):
            with self.subTest(p=p.name):
                d = p.read_bytes()
                s = location.strip_location(d)
                self.assertEqual(len(s), len(d))
                self.assertEqual(location.find_in_bytes(s), set())
                for word in (b"35,0.1234", b"139,0.5678", b"Example City"):
                    self.assertNotIn(word, s)
                self.assertIn(b"ExampleCam" if p.parent == FIX else b"ExampleTool", s)   # ほかの情報は残す
                t = Path(tempfile.mkdtemp()) / "s.jpg"
                t.write_bytes(s)
                info = imageinfo.read_exif_basics(t)
                self.assertFalse(info["gps"])
                self.assertIsNotNone(info["date"])

    def test_thumb_and_iptc(self):
        self.assertEqual(location.find_location(TFIX / "IMG_0300.jpg"), {"exif", "iptc"})   # サムネイルの中・APP13
        self.assertEqual(location.find_location(TFIX / "IMG_0301.jpg"), {"iptc"})
        self.assertEqual(location.describe({"exif", "iptc"}), "あり（Exif・IPTC）")
        for name in ("IMG_0300.jpg", "IMG_0301.jpg"):
            with self.subTest(name=name):
                d = (TFIX / name).read_bytes()
                s = location.strip_location(d)
                app13 = d.index(b"\xff\xed")
                n = struct.unpack(">H", d[app13 + 2:app13 + 4])[0] + 2
                self.assertEqual(len(s), len(d) - n)                    # 長さが変わるのは APP13 の分だけ
                self.assertNotIn(b"Example City", s)
                self.assertNotIn(b"Photoshop 3.0", s)
                self.assertEqual(location.find_in_bytes(s), set())
                self.assertIsNone(location._tiff_thumb(s[s.index(b"Exif\0\0") + 6:]))   # IFD1 はない
                t = Path(tempfile.mkdtemp()) / "s.jpg"
                t.write_bytes(s)
                self.assertIsNotNone(imageinfo.read_exif_basics(t)["date"])          # 撮影日は残す
        d = (FIX / "IMG_0003.jpg").read_bytes()
        self.assertEqual(len(location.strip_location(d)), len(d))   # APP13 がなければ長さは同じ

    def test_thumb_broken(self):
        d = bytearray((TFIX / "IMG_0300.jpg").read_bytes())
        t0 = d.index(b"Exif\0\0") + 6
        tiff = bytes(d[t0:])
        r = location._tiff_thumb(tiff)
        e, link, d1, n, ranges = r
        bad = bytearray(d)
        for i in range(n):                          # サムネイルの長さを、Exif の外まで伸ばす
            p = t0 + d1 + 2 + i * 12
            if struct.unpack("<H", bytes(bad[p:p + 2]))[0] == 0x0202:
                bad[p + 8:p + 12] = struct.pack("<I", 60000)
        with self.assertRaises(location.LocationError):
            location.strip_location(bytes(bad))
        nosos = bytes(d[:d.index(b"\xff\xda")]) + b"\xff\xd9"   # 画素のデータがない JPEG は、形の確認で止める
        with self.assertRaises(location.LocationError):
            location.strip_location(nosos)

    def test_strip_refuses(self):
        with self.assertRaises(location.LocationError):
            location.strip_location((XFIX / "map.png").read_bytes())
        d = bytearray((XFIX / "IMG_0200.jpg").read_bytes())
        ext = b"http://ns.adobe.com/xmp/extension/\x00" + b"0" * 40
        seg = b"\xff\xe1" + struct.pack(">H", len(ext) + 2) + ext
        with self.assertRaises(location.LocationError):
            location.strip_location(bytes(d[:2]) + seg + bytes(d[2:]))
        with self.assertRaises(location.LocationError):
            location.strip_location(b"\xff\xd8\xff\xe1\x00\x40Exif\x00\x00II*\x00")      # 途中で切れた

    def test_plan_strip(self):
        rows = [Row("IMG_0201.jpg", "1.jpg", "", True), Row("map.png", "2.png", "", True)]
        self.assertFalse(rename.plan_strip(rows, XFIX, True))
        self.assertTrue(rows[0].strip)
        self.assertIn("JPEG だけ", rows[1].reason)
        rows = [Row("map.png", "2.png", "", True)]
        self.assertTrue(rename.plan_strip(rows, XFIX, False))       # 最初の値（オフ）では何もしない
        self.assertEqual(rows[0].reason, "")
