# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-11 の共通部品（gpm_core.flea）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import flea  # noqa: E402
from gpm_core.flea import FleaError  # noqa: E402


class TestSquare(unittest.TestCase):
    def test_pad_wide(self):
        s = flea.plan_square(1200, 900, 1080, "pad")
        self.assertEqual((s.w, s.h, s.x, s.y, s.cut_x, s.cut_y), (1080, 810, 0, 135, 0, 0))

    def test_pad_tall(self):
        s = flea.plan_square(900, 1200, 720, "pad")
        self.assertEqual((s.w, s.h, s.x, s.y), (540, 720, 90, 0))

    def test_crop_reports_cut(self):
        s = flea.plan_square(1200, 900, 1080, "crop")
        self.assertEqual((s.w, s.h, s.x, s.cut_x, s.cut_y), (1440, 1080, -180, 150, 0))
        self.assertIn("左右 150px", flea.describe(s, "crop"))

    def test_square_source_no_cut(self):
        s = flea.plan_square(1000, 1000, 1200, "crop")
        self.assertEqual((s.w, s.x, s.cut_x), (1200, 0, 0))

    def test_refuse(self):
        for args in [(1200, 900, 1000, "pad"), (1200, 900, 1080, "fill"), (8001, 10, 1080, "pad"), (0, 10, 1080, "pad")]:
            with self.assertRaises(FleaError):
                flea.plan_square(*args)


class TestBrightness(unittest.TestCase):
    def test_range(self):
        self.assertEqual(flea.check_brightness(-50), -50)
        for v in (51, -51, True, 1.5, "10"):
            with self.assertRaises(FleaError):
                flea.check_brightness(v)

    def test_white_ratio(self):
        rgb = bytes([255, 255, 255, 250, 250, 250, 249, 255, 255, 0, 0, 0])
        self.assertAlmostEqual(flea.white_ratio(rgb), 50.0)
        self.assertEqual(flea.white_ratio(b""), 0.0)

    def test_note(self):
        self.assertIsNone(flea.clip_note(1.0, 5.9))              # 4.9 ポイント
        self.assertIn("1.0% → 6.0%", flea.clip_note(1.0, 6.0))   # 5 ポイント

    def test_color(self):
        self.assertEqual(flea.check_color("#ffffff").upper(), "#FFFFFF")
        for c in ("white", "#FFF", "=1+1"):
            with self.assertRaises(FleaError):
                flea.check_color(c)


class TestCloseup(unittest.TestCase):
    sq = flea.plan_square(1200, 900, 1080, "pad")

    def test_opposite_corner(self):
        c = flea.plan_closeup(self.sq, (812, 372, 64, 40))
        self.assertEqual((c.d, c.ix, c.iy), (454, 32, 594))         # 右上の傷 → 左下の窓
        self.assertAlmostEqual(c.zoom * self.sq.scale, 4.0)          # 元の写真の 4 倍まで
        c = flea.plan_closeup(self.sq, (100, 700, 40, 40))
        self.assertEqual((c.ix, c.iy), (1080 - 454 - 32, 32))        # 左下の傷 → 右上の窓

    def test_auto_zoom_smaller_than_cap(self):
        c = flea.plan_closeup(self.sq, (500, 400, 200, 120))
        self.assertAlmostEqual(c.zoom, 454 * 0.7 / (200 * 0.9))

    def test_refuse(self):
        with self.assertRaises(FleaError):
            flea.plan_closeup(self.sq, (60, 260, 1080, 440))         # 大きすぎる
        with self.assertRaises(FleaError):
            flea.plan_closeup(self.sq, (10, 10, 0, 5))               # 空
        crop = flea.plan_square(1200, 900, 1080, "crop")
        with self.assertRaises(FleaError):
            flea.plan_closeup(crop, (10, 400, 40, 40))               # 切れる側
        small = flea.plan_square(300, 300, 1200, "pad")              # 小さな写真を 4 倍に広げたもの
        with self.assertRaises(FleaError):
            flea.plan_closeup(small, (100, 100, 20, 20))


if __name__ == "__main__":
    unittest.main()
