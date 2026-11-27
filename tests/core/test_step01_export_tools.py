# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-6〜1-8 で足した共通部品のテスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import export, layout  # noqa: E402
from gpm_core.safety import ImageTooLargeError, UnsafePathError  # noqa: E402


class SizeListTest(unittest.TestCase):
    def test_parse(self):
        specs = layout.parse_size_list("1080, 640、320　2x 0.5X 1080")
        self.assertEqual([s.suffix for s in specs], ["_1080", "_640", "_320", "@2x", "@0.5x"])
        self.assertEqual(layout.parse_size_list("1.5x")[0].suffix, "@1.5x")

    def test_reject(self):
        for bad in ["", "   ", "__import__('os').system('x')", "1e3", "-640", "0x10",
                    "15", "10001", "99999", "5x", "0.05x", "1.234x", "2 x", "640px",
                    ", ".join(str(100 + i) for i in range(11)), "1" * 201]:
            with self.assertRaises(ValueError, msg=bad):
                layout.parse_size_list(bad)
        with self.assertRaises(ValueError):
            layout.parse_size_list(None)

    def test_size_for(self):
        edge = layout.parse_size_list("640")[0]
        self.assertEqual(layout.size_for(edge, 1200, 800), (640, 427))
        self.assertEqual(layout.size_for(edge, 800, 1200), (427, 640))
        self.assertEqual(layout.size_for(layout.parse_size_list("2x")[0], 1200, 800), (2400, 1600))
        with self.assertRaises(ImageTooLargeError):
            layout.size_for(layout.parse_size_list("4x")[0], 20000, 100)

    def test_clip_box(self):
        self.assertEqual(layout.clip_box(-20, 100, 500, 50, 400, 300), (0, 100, 400, 50))
        self.assertEqual(layout.clip_box(10, 10, 50, 40, 400, 300), (10, 10, 50, 40))
        self.assertIsNone(layout.clip_box(1000, 1000, 10, 10, 400, 300))
        self.assertIsNone(layout.clip_box(400, 0, 10, 10, 400, 300))


class QuickFolderTest(unittest.TestCase):
    def test_quick_folder(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            src = t / "photo.jpg"
            src.write_bytes(b"x")
            q = export.quick_folder(src)
            self.assertEqual(q, (t / "gpm-export").resolve())
            self.assertTrue(q.is_dir())
            self.assertEqual(export.quick_folder(src), q)        # 2回目もそのまま使う
        with self.assertRaises(ValueError):
            export.quick_folder(None)

    def test_refuse_link_and_file(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "a").mkdir()
            (t / "elsewhere").mkdir()
            os.symlink(t / "elsewhere", t / "a" / "gpm-export")
            with self.assertRaises(UnsafePathError):
                export.quick_folder(t / "a" / "photo.jpg")
            (t / "b").mkdir()
            (t / "b" / "gpm-export").write_text("file")
            with self.assertRaises(UnsafePathError):
                export.quick_folder(t / "b" / "photo.jpg")

    def test_check_out_dir(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            self.assertEqual(export.check_out_dir(t), t.resolve())
            os.symlink(t, t / "link")
            for bad in (None, t / "nothing", t / "link"):
                with self.assertRaises(ValueError):
                    export.check_out_dir(bad)


class LayerNamesTest(unittest.TestCase):
    def test_stems(self):
        self.assertEqual(export.layer_file_stems(["../../evil", "CON", "Logo", "logo", "", "a\x00b"],
                                                 numbered=False),
                         ["_.._evil", "_CON", "Logo", "logo_2", "layer", "a_b"])
        self.assertEqual(export.layer_file_stems(["Logo", "logo"]), ["01-Logo", "02-logo"])
        stems = export.layer_file_stems(["x"] * 3, numbered=False)
        self.assertEqual(stems, ["x", "x_2", "x_3"])
        long = export.layer_file_stems(["あ" * 300], numbered=False)[0]
        self.assertLessEqual(len(long), export.MAX_LAYER_NAME)
        for s in export.layer_file_stems(["a/b", "c\\d", "..", "e:f"], numbered=False):
            self.assertNotIn("/", s)
            self.assertNotIn("\\", s)
            self.assertNotEqual(s, "..")

    def test_limit(self):
        export.layer_file_stems(["x"] * export.MAX_LAYERS)
        with self.assertRaises(ValueError):
            export.layer_file_stems(["x"] * (export.MAX_LAYERS + 1))


if __name__ == "__main__":
    unittest.main()
