# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1で足した共通部品のテスト（GIMP なしで動く）。"""
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import export, layout, metatags, recipe, report  # noqa: E402
from gpm_core.imageinfo import UnknownImageError, read_image_info  # noqa: E402
from gpm_core.safety import ImageTooLargeError, UnsafePathError  # noqa: E402

FIX = REPO / "tests" / "fixtures" / "step01"


def png_header(w, h):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))


class ImageInfoTest(unittest.TestCase):
    def test_fixtures(self):
        expect = {"photo_gps.jpg": ("jpeg", 1200, 800), "portrait.png": ("png", 600, 900),
                  "square.webp": ("webp", 500, 500), "indexed.gif": ("gif", 400, 300),
                  "rotated.jpg": ("jpeg", 800, 600), "bomb.png": ("png", 40000, 40000)}
        for name, (fmt, w, h) in expect.items():
            info = read_image_info(FIX / name)
            self.assertEqual((info.format, info.width, info.height), (fmt, w, h), name)

    def test_extension_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "really_png.jpg"
            p.write_bytes(png_header(10, 20))
            self.assertEqual(read_image_info(p).format, "png")

    def test_not_image(self):
        with self.assertRaises(UnknownImageError):
            read_image_info(FIX / "not_image.jpg")

    def test_bmp_tiff(self):
        with tempfile.TemporaryDirectory() as d:
            bmp = Path(d) / "a.bmp"
            bmp.write_bytes(b"BM" + b"\0" * 16 + struct.pack("<ii", 33, -44) + b"\0" * 30)
            info = read_image_info(bmp)
            self.assertEqual((info.width, info.height), (33, 44))
            tif = Path(d) / "a.tif"
            ifd = struct.pack("<H", 2) + struct.pack("<HHII", 256, 3, 1, 70) + struct.pack("<HHII", 257, 4, 1, 80)
            tif.write_bytes(b"II*\x00" + struct.pack("<I", 8) + ifd + b"\0" * 4)
            info = read_image_info(tif)
            self.assertEqual((info.format, info.width, info.height), ("tiff", 70, 80))


class LayoutTest(unittest.TestCase):
    def test_orientation(self):
        self.assertEqual(layout.orientation(1200, 800), "landscape")
        self.assertEqual(layout.orientation(600, 900), "portrait")
        self.assertEqual(layout.orientation(1000, 1010), "square")

    def test_fit(self):
        self.assertEqual(layout.fit_long_edge(1200, 800, 640), (640, 427))
        self.assertEqual(layout.fit_long_edge(500, 500, 640), (500, 500))
        self.assertEqual(layout.fit_long_edge(500, 500, 640, allow_upscale=True), (640, 640))
        self.assertEqual(layout.fit_long_edge(500, 300, 0), (500, 300))
        self.assertEqual(layout.fit_within(600, 900, 1080, 1080, True), (720, 1080))

    def test_grid(self):
        g = layout.grid_layout(5, 4, 200, 200, gap=16, margin=32, label_height=28)
        self.assertEqual((g.sheet_width, g.sheet_height), (912, 64 + 2 * 228 + 16))
        self.assertEqual(g.cells[4], (32, 32 + 228 + 16))

    def test_grid_too_large(self):
        with self.assertRaises(ImageTooLargeError):
            layout.grid_layout(100, 100, 1024, 1024)

    def test_paginate_and_a4(self):
        self.assertEqual(layout.paginate([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])
        dpi = layout.a4_resolution(2970, 2100)            # 横長 → 297mm×210mm に収める
        self.assertAlmostEqual(2970 / dpi * 25.4, 297.0, places=3)


class RecipeTest(unittest.TestCase):
    def test_presets_are_valid(self):
        for p in sorted((REPO / "code" / "step01" / "gpm-conditional" / "recipes").glob("*.json")):
            recipe.load_recipe_file(p)

    def test_choose(self):
        r = recipe.load_recipe_text(json.dumps({"version": 1, "rules": [
            {"name": "縦", "when": {"orientation": "portrait"}, "do": {"long_edge": 100}}],
            "default": {"skip": True, "quality": 70}}))
        name, act = recipe.choose_action(r, "png", 600, 900)
        self.assertEqual((name, act["long_edge"], act["skip"], act["quality"]), ("縦", 100, False, 70))
        name, act = recipe.choose_action(r, "png", 900, 600)
        self.assertEqual((name, act["skip"]), ("default", True))

    def test_rejects(self):
        bad = [
            "{'version': 1}",                                            # JSON ではない
            json.dumps({"version": 2}),
            json.dumps({"version": 1, "default": {"command": "x"}}),     # 知らない項目
            json.dumps({"version": 1, "default": {"quality": 101}}),     # 範囲外
            json.dumps({"version": 1, "default": {"quality": True}}),    # 型が違う
            json.dumps({"version": 1, "default": {"suffix": "../x"}}),   # 名前に使えない文字
            json.dumps({"version": 1, "default": {"background": "red"}}),
            json.dumps({"version": 1, "default": {"pad": True}}),        # pad には枠が必要
            json.dumps({"version": 1, "rules": [{"when": {}}]}),         # do がない
            '{"version": 1, "default": {"quality": NaN}}',
            json.dumps({"version": 1, "rules": [{"do": {}}] * 51}),      # ルールが多すぎる
        ]
        for text in bad:
            with self.assertRaises(recipe.RecipeError, msg=text):
                recipe.load_recipe_text(text)

    def test_size_limit(self):
        with self.assertRaises(recipe.RecipeError):
            recipe.load_recipe_text(json.dumps({"version": 1, "name": "x" * 70000}))


class ExportTest(unittest.TestCase):
    def test_list_images(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "b10.png").write_bytes(png_header(1, 1))
            (d / "b2.png").write_bytes(png_header(1, 1))
            (d / "note.txt").write_text("x")
            (d / ".hidden.png").write_bytes(png_header(1, 1))
            (d / "empty.png").write_bytes(b"")
            (d / "sub").mkdir()
            if os.name != "nt":
                os.symlink("/etc/hostname", d / "link.png")
            files, skipped = export.list_images(d)
            self.assertEqual([f.name for f in files], ["b2.png", "b10.png"])
            reasons = dict(skipped)
            self.assertIn("note.txt", reasons)
            self.assertIn("empty.png", reasons)
            if os.name != "nt":
                self.assertIn("link.png", reasons)

    def test_max_files(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(5):
                (Path(d) / f"{i}.png").write_bytes(png_header(1, 1))
            files, skipped = export.list_images(d, max_files=3)
            self.assertEqual(len(files), 3)
            self.assertEqual(len(skipped), 2)

    def test_check_folders(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                export.check_folders(d, d)
            with self.assertRaises(ValueError):
                export.check_folders(d, None)

    def test_output_name_and_reserve(self):
        self.assertEqual(export.output_name(Path("../../写真 1.PNG"), "jpeg"), "写真 1.jpg")
        self.assertEqual(export.output_name(Path("con.png"), "png"), "_con.png")
        with tempfile.TemporaryDirectory() as d:
            a = export.reserve_output(d, "a.jpg")
            b = export.reserve_output(d, "a.jpg")
            self.assertEqual((a.name, b.name), ("a.jpg", "a (2).jpg"))
            c = export.reserve_output(d, "../../evil.jpg")      # 区切りは消える
            self.assertEqual(c.parent, Path(d).resolve())
            export.release_output(c)
            self.assertFalse(c.exists())
            a.write_bytes(b"data")
            export.release_output(a)                             # 中身があるものは消さない
            self.assertTrue(a.exists())


class ReportTest(unittest.TestCase):
    def test_safe_cell(self):
        self.assertEqual(report.safe_cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(report.safe_cell("@SUM"), "'@SUM")
        self.assertEqual(report.safe_cell("a\nb"), "a b")
        self.assertEqual(report.safe_cell("普通.png"), "普通.png")
        self.assertEqual(report.safe_cell("-26.57"), "-26.57")          # ただの数はそのまま（1-22）
        self.assertEqual(report.safe_cell("-3"), "-3")
        for bad in ("-1+2", "-2+3+cmd|' /C calc'!A0", "-1e3", "+5", "-", "-1.", "-1.2.3", "-１２"):
            self.assertTrue(report.safe_cell(bad).startswith("'"), bad)

    def test_safe_cell_old_cases_still_quoted(self):
        for bad in ("=1+2", "+1", "-x", "@SUM(A1)", "\tabc", "\t=1+2", "\rabc", "\nabc"):
            self.assertTrue(report.safe_cell(bad).startswith("'"), repr(bad))
        self.assertEqual(report.safe_cell("１２３"), "１２３")              # 全角数字だけは式の始まりではない
        self.assertEqual(report.safe_cell(-26.57), "-26.57")               # float のままでも数のまま

    def test_safe_cell_fullwidth_signs(self):
        for bad in ("＝1+2", "＋5", "－1", "＠SUM(A1)", "＝HYPERLINK(\"http://example.invalid\")",
                    "\u22121+2", "\ufe661+2", "\ufe625", "\ufe631"):
            got = report.safe_cell(bad)
            self.assertEqual(got, "'" + bad, repr(bad))

    def test_safe_cell_blank_then_formula(self):
        cases = {
            " =1+2": "' =1+2",
            "   @SUM(A1)": "'   @SUM(A1)",
            "\u3000=1+2": "'\u3000=1+2",                  # 全角の空白
            "\u3000\u3000＝1+2": "'\u3000\u3000＝1+2",
            "\r=1+2": "' =1+2",                             # 改行を空白にしたあとでも見る
            "\n=1+2": "' =1+2",
            "a\n=1": "a =1",                                # 途中の改行は始まりではない
            "\x00=1+2": "' =1+2",                           # NUL
            "\u200b=1+2": "'\u200b=1+2",                   # ゼロ幅の空白
            "\ufeff+5": "'\ufeff+5",
            " \t =1": "' \t =1",
        }
        for value, want in cases.items():
            self.assertEqual(report.safe_cell(value), want, repr(value))

    def test_safe_cell_plain_numbers_after_blank(self):
        self.assertEqual(report.safe_cell(" -26.57"), " -26.57")
        self.assertEqual(report.safe_cell("\u3000-3"), "\u3000-3")
        self.assertTrue(report.safe_cell("\t-26.57").startswith("'"))   # タブで始まるものは、数でも ' をつける
        self.assertTrue(report.safe_cell(" -1+2").startswith("'"))
        self.assertTrue(report.safe_cell(" －26.57").startswith("'"))     # 全角のマイナスは、ただの数とみなさない


class MetaTagsTest(unittest.TestCase):
    def test_has_gps(self):
        h = metatags.has_gps
        self.assertTrue(h(["Exif.GPSInfo.GPSLatitude", "Exif.GPSInfo.GPSLongitude"]))
        self.assertTrue(h(["Exif.GPSInfo.GPSAltitude"]))          # 高度だけでも「あり」
        self.assertTrue(h(["Exif.GPSInfo.GPSTimeStamp"]))         # 時刻だけでも「あり」
        self.assertTrue(h(["Exif.GPSInfo.GPSVersionID"]))         # 位置がなくても安全側で「あり」
        self.assertTrue(h(["Exif.Image.GPSTag"]))
        self.assertTrue(h([], ["Xmp.exif.GPSAltitude"]))
        self.assertFalse(h(["Exif.Image.Make", "Exif.Photo.DateTimeOriginal"]))
        self.assertFalse(h([], ["Xmp.dc.title", "Xmp.xmp.CreatorTool"]))
        self.assertFalse(h([], []))


if __name__ == "__main__":
    unittest.main()
