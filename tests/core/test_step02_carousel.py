# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-13 の共通部品（gpm_core.carousel）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import carousel  # noqa: E402
from gpm_core.carousel import CarouselError  # noqa: E402


class TestPlan(unittest.TestCase):
    def test_auto_exact(self):
        p = carousel.make_plan(4800, 1500)
        self.assertEqual((p.count, p.w, p.h, p.x, p.y, p.cut_x, p.cut_y), (4, 4320, 1350, 0, 0, 0, 0))
        self.assertEqual(carousel.seams(p), [1200.0, 2400.0, 3600.0])
        self.assertEqual(carousel.notes(p), [])

    def test_auto_count(self):
        self.assertEqual(carousel.auto_count(4800, 1500, "1x1"), 3)
        self.assertEqual(carousel.auto_count(1000, 1000), 2)       # 2 枚より少なくしない
        self.assertEqual(carousel.auto_count(12000, 100), 20)      # 20 枚より多くしない

    def test_crop_reports_cut(self):
        p = carousel.make_plan(4800, 1500, count=3)
        self.assertEqual((p.cut_x, p.cut_y), (600, 0))
        self.assertIn("左右 600px", carousel.describe(p))
        self.assertTrue(any("約 25%" in t for t in carousel.notes(p)))

    def test_pad(self):
        p = carousel.make_plan(4800, 1500, count=3, fit="pad")
        self.assertEqual((p.w, p.h, p.x, p.y, p.cut_x), (3240, 1013, 0, 168, 0))
        self.assertIn("上下 168px", carousel.describe(p))

    def test_many_and_upscale(self):
        p = carousel.make_plan(4800, 1500, count=12)
        t = " ".join(carousel.notes(p))
        self.assertNotIn("10 枚", t)                               # 上限は 20 枚（10 枚の決まりは古い）
        self.assertIn("2.70 倍", t)

    def test_seam_hits(self):
        p = carousel.make_plan(4800, 1500)
        self.assertEqual(carousel.seam_hits(p, (2250, 600, 300, 260)), [2])
        self.assertEqual(carousel.seam_hits(p, (2400, 600, 100, 100)), [])    # 端がちょうど切れ目なら、またがない
        self.assertEqual(carousel.seam_hits(p, None), [])
        self.assertEqual(carousel.seam_hits(carousel.make_plan(4800, 1500, count=5), (2250, 600, 300, 260)), [])

    def test_refuse(self):
        for bad in (1, 21, -1, True, 2.0):
            with self.assertRaises(CarouselError):
                carousel.make_plan(4800, 1500, count=bad)
        with self.assertRaises(CarouselError):
            carousel.make_plan(12001, 100)
        with self.assertRaises(CarouselError):
            carousel.make_plan(4800, 1500, ratio="9x16")
        with self.assertRaises(CarouselError):
            carousel.check_color("white")
        with self.assertRaises(ValueError):                        # 帯が 1 億画素をこえる
            carousel.make_plan(1000, 1000, ratio="3x4", count=20)


class TestNames(unittest.TestCase):
    def test_names(self):
        self.assertEqual(carousel.slide_names("pano", 3), ["pano-01.jpg", "pano-02.jpg", "pano-03.jpg"])

    def test_one_taken_moves_all(self):
        self.assertEqual(carousel.slide_names("pano", 2, ["PANO-02.jpg"]), ["pano-2-01.jpg", "pano-2-02.jpg"])
        self.assertEqual(carousel.slide_names("pano", 2, ["pano-01.jpg", "pano-2-02.jpg"]),
                         ["pano-3-01.jpg", "pano-3-02.jpg"])

    def test_unsafe_stem(self):
        n = carousel.slide_names("../a/b", 2)
        self.assertTrue(all("/" not in x and ".." not in x for x in n), n)


if __name__ == "__main__":
    unittest.main()
