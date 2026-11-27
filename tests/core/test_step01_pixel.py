# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-15・1-16 の共通部品（gpm_core.pixel）のテスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import pixel  # noqa: E402


class TestAlpha(unittest.TestCase):
    def test_mask(self):
        alpha = bytes([0, 1, 26, 127, 128, 255])
        self.assertEqual(pixel.mask_from_alpha(alpha, 128), bytes([0, 0, 0, 0, 255, 255]))
        self.assertEqual(pixel.mask_from_alpha(alpha, 1), bytes([0, 255, 255, 255, 255, 255]))
        for bad in (0, 256, True, 1.5):
            with self.assertRaises(ValueError):
                pixel.threshold_table(bad)

    def test_ratio_and_pad(self):
        self.assertEqual(pixel.transparency_ratio(bytes([0, 0, 255, 255])), 0.5)
        self.assertEqual(pixel.transparency_ratio(b""), 0.0)
        self.assertEqual(pixel.sticker_pad(24), 28)
        self.assertEqual(pixel.sticker_pad(100), 110)
        with self.assertRaises(ValueError):
            pixel.sticker_pad(0)


class TestScale(unittest.TestCase):
    def test_integer_scale(self):
        self.assertEqual(pixel.integer_scale(16, 16, 4), (4, 64, 64))
        self.assertEqual(pixel.integer_scale(16, 12, 16, 100), (6, 96, 72))
        with self.assertRaises(ValueError):
            pixel.integer_scale(16, 16, 4, 10)          # 上限が元より小さい
        with self.assertRaises(ValueError):
            pixel.integer_scale(1200, 800, 2)            # 元の絵が大きすぎる
        for bad in (0, 17, 1.5, True):
            with self.assertRaises(ValueError):
                pixel.integer_scale(16, 16, bad)


class TestPalette(unittest.TestCase):
    def test_parse(self):
        text = "GIMP Palette\nName: t\nColumns: 4\n# c\n  0   0   0 黒\n255 255 255\n0 0 0 dup\n"
        self.assertEqual(pixel.parse_gpl(text), [(0, 0, 0), (255, 255, 255)])

    def test_rejects(self):
        bad = ["JASC-PAL\n0 0 0\n1 1 1\n", "GIMP Palette\n0 0 0\n", "GIMP Palette\n0 0 0\n256 0 0\n",
               "GIMP Palette\n0 0 0\nabc\n", "GIMP Palette\n0 0 0\n1 2\n",
               "GIMP Palette\n" + "".join(f"{i % 256} {i // 256} 0\n" for i in range(257)),
               "GIMP Palette\n" + "#\n" * 2001, "GIMP Palette\n" + "#" * (64 * 1024)]
        for t in bad:
            with self.assertRaises(ValueError):
                pixel.parse_gpl(t)

    def test_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.gpl"
            p.write_text("GIMP Palette\n0 0 0\n255 0 0\n", encoding="utf-8")
            self.assertEqual(len(pixel.read_gpl_file(p)), 2)
            link = Path(d) / "l.gpl"
            os.symlink(p, link)
            for bad in (link, Path(d) / "none.gpl"):
                with self.assertRaises(ValueError):
                    pixel.read_gpl_file(bad)
            txt = Path(d) / "a.txt"
            txt.write_text("GIMP Palette\n0 0 0\n255 0 0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                pixel.read_gpl_file(txt)
        self.assertEqual(pixel.hex_color((224, 64, 0)), "#E04000")


if __name__ == "__main__":
    unittest.main()
