# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-17・1-18 の共通部品（gpm_core.compare・gpm_core.layers）のテスト（GIMP なしで動く）。"""
import math
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import compare, layers  # noqa: E402


class TestQuality(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(compare.parse_quality_list("90, 75, 60"), [90, 75, 60])
        self.assertEqual(compare.parse_quality_list("60 90、75，90"), [90, 75, 60])
        self.assertEqual(compare.parse_quality_list("100,1"), [100, 1])

    def test_rejects(self):
        for bad in ("", " , ", "0", "101", "75.5", "-5", "1e2", "__import__('os')", "9" * 4,
                    "1,2,3,4,5,6,7", "x" * 101, None, 90):
            with self.assertRaises(ValueError, msg=repr(bad)):
                compare.parse_quality_list(bad)


class TestDiff(unittest.TestCase):
    def test_squares_table(self):
        self.assertEqual(compare.SQUARES[255], 65025)
        self.assertEqual(compare.SQUARES[-255], 65025)
        self.assertEqual(compare.SQUARES[-1], 1)

    def test_error(self):
        a, b = bytes([0, 10, 255, 128]), bytes([0, 13, 0, 120])
        self.assertEqual(compare.squared_error(a, b), 9 + 65025 + 64)
        self.assertEqual(compare.max_difference(a, b), 255)
        self.assertTrue(math.isinf(compare.psnr(a, a)))
        self.assertEqual(compare.psnr_text(compare.psnr(a, a)), "差なし")
        # 全部 1 ずれたら MSE=1、PSNR=20*log10(255)=48.13dB
        self.assertAlmostEqual(compare.psnr(bytes([10] * 9), bytes([11] * 9)), 48.1308, places=3)
        with self.assertRaises(ValueError):
            compare.squared_error(b"\x00", b"\x00\x00")
        with self.assertRaises(ValueError):
            compare.psnr(b"", b"")

    def test_size_text(self):
        self.assertEqual(compare.size_text(1000), "1000B")
        self.assertEqual(compare.size_text(114074), "111.4KB")
        self.assertEqual(compare.size_text(1258291), "1.20MB")

    def test_box(self):
        self.assertEqual(compare.compare_box(800, 600, 160), (320, 220, 160, 160))
        self.assertEqual(compare.compare_box(800, 600, 160, (700, 0, 100, 40)), (640, 0, 160, 160))
        self.assertEqual(compare.compare_box(100, 50, 160), (0, 0, 100, 50))
        for bad in (15, 1001):
            with self.assertRaises(ValueError):
                compare.compare_box(800, 600, bad)


class TestLayerNames(unittest.TestCase):
    def test_auto(self):
        for n in ("レイヤー", "Layer", "Layer #3", "レイヤー のコピー", "Layer copy #2", "Pasted Layer",
                  "貼り付けられたレイヤー", "テキストレイヤー", "Text Layer #1", "レイヤーグループ", "クリップボード"):
            self.assertTrue(layers.is_auto_name(n), n)
        for n in ("背景", "Background", "背景のコピー", "ロゴ", "ロゴ のコピー", "Layer2", "my Layer", "", None):
            self.assertFalse(layers.is_auto_name(n), n)
        self.assertEqual(layers.base_name("ロゴ のコピー #2"), "ロゴ")

    def test_clean(self):
        self.assertEqual(layers.clean_label("夏の\nセール\u202e!\u200b"), "夏の セール!")
        self.assertEqual(len(layers.clean_label("あ" * 100)), layers.MAX_NAME)
        self.assertTrue(layers.clean_label("あ" * 100).endswith("…"))
        self.assertEqual(layers.text_name("  \n "), "")
        self.assertEqual(layers.text_name("SALE 50%"), "文字：SALE 50%")
        self.assertEqual(layers.fill_name(224, 0, 15), "ベタ #E0000F")
        self.assertEqual(layers.picture_name(120, 80), "絵 120x80")
        for bad in ((256, 0, 0), (-1, 0, 0), (1.5, 0, 0), (True, 0, 0)):
            with self.assertRaises(ValueError):
                layers.fill_name(*bad)


if __name__ == "__main__":
    unittest.main()
