# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-1・2-2 の共通部品（gpm_core.annotate・gpm_core.diff）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import annotate, diff  # noqa: E402


class TestAnnotate(unittest.TestCase):
    def test_anchors_take_the_middle_of_each_triple(self):
        cps = [0, 0, 10, 20, 0, 0, 5, 5, 30, 40, 5, 5]
        self.assertEqual(annotate.anchors(cps), [(10, 20), (30, 40)])
        with self.assertRaises(ValueError):
            annotate.anchors([1, 2, 3])

    def test_numbers_limit(self):
        self.assertEqual(annotate.numbers_for(3, 1), [1, 2, 3])
        self.assertEqual(annotate.numbers_for(1, 99), [99])
        for count, start in ((0, 1), (100, 1), (2, 99)):
            with self.assertRaises(ValueError):
                annotate.numbers_for(count, start)

    def test_circle_stays_inside(self):
        self.assertEqual(annotate.circle_box(5, 5, 36, 640, 400), (0, 0))
        self.assertEqual(annotate.circle_box(638, 399, 36, 640, 400), (604, 364))
        self.assertEqual(annotate.circle_box(320, 200, 36, 640, 400), (302, 182))
        with self.assertRaises(ValueError):
            annotate.circle_box(10, 10, 50, 40, 40)

    def test_text_color_by_contrast(self):
        self.assertEqual(annotate.text_color_for((211, 47, 47)), (255, 255, 255))
        self.assertEqual(annotate.text_color_for((255, 214, 0)), (0, 0, 0))
        self.assertAlmostEqual(annotate.contrast((0, 0, 0), (255, 255, 255)), 21.0, places=6)
        self.assertAlmostEqual(annotate.contrast((211, 47, 47), (255, 255, 255)), 4.98, places=2)
        self.assertAlmostEqual(annotate.contrast((211, 47, 47), (0, 0, 0)), 4.22, places=2)

    def test_arrow_tip_ends_at_last_point(self):
        shaft, tri = annotate.arrow_shape([(100, 300), (300, 300)], 4)
        self.assertEqual(tri[0], (300, 300))
        self.assertEqual(shaft[-1], (284.0, 300.0))
        with self.assertRaises(ValueError):
            annotate.arrow_shape([(20, 200), (40, 200), (50, 200)], 4)
        with self.assertRaises(ValueError):
            annotate.arrow_shape([(20, 200)], 4)

    def test_style_ranges(self):
        annotate.check_style(36, 4, 1, 50)
        for args in ((15, 4, 1, 50), (201, 4, 1, 50), (36, 0, 1, 50), (36, 41, 1, 50),
                     (36, 4, 0, 50), (36, 4, 100, 50), (36, 4, 1, 9), (36, 4, 1, 91),
                     ("36", 4, 1, 50), (True, 4, 1, 50)):
            with self.assertRaises(ValueError, msg=repr(args)):
                annotate.check_style(*args)

    def test_frame_radius(self):
        self.assertEqual(annotate.frame_radius(180, 68, 4), 12)
        self.assertEqual(annotate.frame_radius(20, 20, 4), 5)


class TestDiff(unittest.TestCase):
    def test_pixel_diff_uses_the_largest_channel(self):
        a = bytes([10, 20, 30, 255, 0, 0, 0, 255])
        b = bytes([12, 20, 90, 255, 0, 0, 0, 200])
        self.assertEqual(diff.pixel_diff(a, b), bytes([60, 55]))

    def test_both_transparent_is_same(self):
        a = bytes([255, 0, 0, 0])
        b = bytes([0, 0, 255, 0])
        self.assertEqual(diff.pixel_diff(a, b), bytes([0]))
        c = bytes([0, 0, 255, 1])
        self.assertEqual(diff.pixel_diff(a, c), bytes([255]))

    def test_threshold(self):
        a = bytes([100, 100, 100, 255] * 3)
        b = bytes([100, 100, 100, 255, 116, 100, 100, 255, 117, 100, 100, 255])
        mask, n, biggest = diff.diff_mask(a, b, 16)
        self.assertEqual((mask, n, biggest), (bytes([0, 0, 255]), 1, 17))
        self.assertEqual(diff.diff_mask(a, b, 0)[1], 2)
        for bad in (-1, 256, 1.5, "16", True):
            with self.assertRaises(ValueError, msg=repr(bad)):
                diff.check_threshold(bad)

    def test_bounding_box(self):
        m = bytes([0, 0, 0, 0,
                   0, 255, 0, 0,
                   0, 0, 0, 255])
        self.assertEqual(diff.bounding_box(m, 4), (1, 1, 3, 2))
        self.assertIsNone(diff.bounding_box(bytes(8), 4))
        with self.assertRaises(ValueError):
            diff.bounding_box(bytes(7), 4)

    def test_checks(self):
        with self.assertRaises(ValueError):
            diff.check_same_size((640, 400), (640, 401))
        diff.check_same_size((640, 400), (640, 400))
        with self.assertRaises(ValueError):
            diff.check_pixels(5000, 4000)
        with self.assertRaises(ValueError):
            diff.pixel_diff(bytes(4), bytes(8))
        with self.assertRaises(ValueError):
            diff.pixel_diff(b"", b"")

    def test_ratio_text(self):
        self.assertEqual(diff.ratio_text(0, 100), "0.00%")
        self.assertEqual(diff.ratio_text(1, 256000), "0.01% 未満")
        self.assertEqual(diff.ratio_text(1600, 256000), "0.62%")


if __name__ == "__main__":
    unittest.main()
