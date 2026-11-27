# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-3 の共通部品（gpm_core.batch）のテスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import batch, imageinfo  # noqa: E402
import struct  # noqa: E402


def jpeg_with_orientation(value, endian="<", count_override=None):
    """向きの情報だけを持つ、小さな JPEG の先頭（SOI・APP1・SOF0）を作る。"""
    e = endian
    bo = b"II" if e == "<" else b"MM"
    entries = struct.pack(e + "HHI", 0x0112, 3, 1) + struct.pack(e + "H", value) + b"\0\0"
    ifd = struct.pack(e + "H", 1 if count_override is None else count_override) + entries + b"\0\0\0\0"
    tiff = bo + struct.pack(e + "HI", 42, 8) + ifd
    app1 = b"Exif\0\0" + tiff
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 8, 8, 600, 800, 1)
    return b"\xff\xd8" + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + sof + b"\xff\xd9"

OK = '{"steps":[{"do":"resize","long_edge":600},{"do":"border","px":20}],"output":{"format":"jpeg"}}'


class TestRecipe(unittest.TestCase):
    def test_good_recipe_gets_defaults(self):
        r = batch.load_batch_text(OK)
        self.assertEqual(r["steps"][0], {"do": "resize", "long_edge": 600, "allow_upscale": False})
        self.assertEqual(r["steps"][1]["color"], "#FFFFFF")
        self.assertEqual(r["output"], {"format": "jpeg", "quality": 85, "suffix": ""})

    def test_rejects(self):
        bad = [
            '{"steps":[{"do":"resize","long_egde":600}],"output":{"format":"png"}}',
            '{"steps":[{"do":"rm"}],"output":{"format":"png"}}',
            '{"steps":[{"do":"resize","long_edge":true}],"output":{"format":"png"}}',
            '{"steps":[{"do":"resize","long_edge":5}],"output":{"format":"png"}}',
            '{"steps":[{"do":"border","px":20,"color":"red"}],"output":{"format":"png"}}',
            '{"steps":[{"do":"adjust","kind":"blur","strength":10}],"output":{"format":"png"}}',
            '{"steps":[{"do":"adjust","kind":"brightness","strength":500}],"output":{"format":"png"}}',
            '{"steps":[],"output":{"format":"png"}}',
            '{"steps":[{"do":"grayscale"}],"output":{"format":"gif"}}',
            '{"steps":[{"do":"grayscale"}],"output":{"format":"png","suffix":"../x"}}',
            '{"steps":[{"do":"grayscale"}],"output":{"format":"png"},"output":{"format":"png"}}',
            '{"steps":[{"do":"grayscale"}],"output":{"format":"png","quality":NaN}}',
            '{"steps":[' + ",".join(['{"do":"grayscale"}'] * 11) + '],"output":{"format":"png"}}',
        ]
        for text in bad:
            with self.assertRaises(batch.RecipeError, msg=text):
                batch.load_batch_text(text)

    def test_order_matters_for_size(self):
        frame_first = batch.load_batch_text('{"steps":[{"do":"border","px":20},{"do":"resize","long_edge":600}],'
                                            '"output":{"format":"png"}}')["steps"]
        self.assertEqual(batch.planned_size(1200, 800, frame_first), (600, 406))
        self.assertEqual(batch.planned_size(1200, 800, batch.load_batch_text(OK)["steps"]), (640, 440))
        self.assertEqual(batch.describe(batch.load_batch_text(OK)["steps"]), "縮める（長い辺 600） → 枠（20px・#FFFFFF）")


class TestOrientation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name) / "a.jpg"

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, data):
        self.p.write_bytes(data)
        return imageinfo.read_orientation(self.p)

    def test_reads_both_byte_orders(self):
        self.assertEqual(self.read(jpeg_with_orientation(6, "<")), 6)
        self.assertEqual(self.read(jpeg_with_orientation(8, ">")), 8)
        self.assertEqual(imageinfo.read_image_info(self.p), imageinfo.ImageInfo("jpeg", 800, 600))

    def test_broken_or_missing_is_one(self):
        self.assertEqual(self.read(jpeg_with_orientation(99)), 1)                       # 範囲の外
        self.assertEqual(self.read(jpeg_with_orientation(6, count_override=60000)), 6)  # 数がおかしくても、はみ出さない
        self.assertEqual(self.read(jpeg_with_orientation(6)[:30]), 1)                   # 途中で切れた
        self.assertEqual(self.read(b"\x89PNG\r\n\x1a\n" + b"\0" * 40), 1)            # JPEG でない
        self.assertEqual(self.read(b"\xff\xd8\xff\xda\0\x02"), 1)                     # Exif がない

    def test_oriented_size(self):
        self.assertEqual(imageinfo.oriented_size(800, 600, 6), (600, 800))
        self.assertEqual(imageinfo.oriented_size(800, 600, 3), (800, 600))
        self.assertEqual(imageinfo.read_orientation(REPO / "tests/fixtures/step01/rotated.jpg"), 6)
        self.assertEqual(imageinfo.read_orientation(REPO / "tests/fixtures/step01/photo_gps.jpg"), 1)


class TestFolders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.src = self.base / "in"
        (self.src / "2025").mkdir(parents=True)
        (self.src / "a" / "b" / "c" / "d").mkdir(parents=True)
        for rel in ("x.jpg", "2025/x.jpg", "a/b/c/c.png", "a/b/c/d/deep.png", "note.txt", ".hidden.png"):
            (self.src / rel).write_bytes(b"1234")
        (self.src / "empty.png").write_bytes(b"")
        os.symlink("/etc/hostname", self.src / "l.png")
        os.symlink("/etc", self.src / "ldir")

    def tearDown(self):
        self.tmp.cleanup()

    def test_nested_folders_are_refused(self):
        out = self.base / "out"
        out.mkdir()
        self.assertEqual(batch.check_folders(self.src, out)[1], out.resolve())
        for a, b in ((self.src, self.src), (self.src, self.src / "2025"), (self.src / "2025", self.src)):
            with self.assertRaises(ValueError):
                batch.check_folders(a, b)
        os.symlink(out, self.base / "lout")
        with self.assertRaises(ValueError):
            batch.check_folders(self.src, self.base / "lout")

    def test_walk(self):
        files, skipped = batch.walk_images(self.src, subfolders=True)
        self.assertEqual([p.as_posix() for p in files], ["2025/x.jpg", "a/b/c/c.png", "x.jpg"])
        reasons = dict(skipped)
        self.assertIn("リンク", reasons["l.png"])
        self.assertIn("リンク", reasons["ldir"])
        self.assertIn("階層", reasons["a/b/c/d/"])
        self.assertIn("空", reasons["empty.png"])
        self.assertIn("隠しファイル", reasons[".hidden.png"])
        flat, _ = batch.walk_images(self.src, subfolders=False)
        self.assertEqual([p.as_posix() for p in flat], ["x.jpg"])
        few, skipped = batch.walk_images(self.src, subfolders=True, max_files=1)
        self.assertEqual(len(few), 1)
        self.assertTrue(any("上限" in r for _, r in skipped))

    def test_out_parts_are_safe(self):
        self.assertEqual(batch.out_parts(Path("2026/春/a.png")), ["2026", "春"])
        self.assertEqual(batch.out_parts(Path("a.png")), [])
        self.assertEqual(batch.out_parts(Path("CON/x:y/a.png")), ["_CON", "x_y"])


if __name__ == "__main__":
    unittest.main()
