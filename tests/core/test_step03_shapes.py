# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import shapes as S  # noqa: E402

BOX = (100.0, 50.0, 300.0, 250.0)


class TestShapes(unittest.TestCase):
    def test_polygon_top_vertex(self):
        t = S.polygon(BOX, 5)
        self.assertEqual(len(t), 5)
        self.assertAlmostEqual(S.top_point(t)[0], 200.0)
        self.assertAlmostEqual(S.top_point(t)[1], 50.0)

    def test_star_points(self):
        t = S.star(BOX, 5, 38)
        self.assertEqual(len(t), 10)
        anchors = [b for _a, b, _c in t]
        d = [math.hypot(x - 200, y - 150) for x, y in anchors]
        self.assertAlmostEqual(d[0], 100.0)
        self.assertAlmostEqual(d[1], 38.0)

    def test_rounded_rect(self):
        t = S.rounded_rect(BOX, 25)
        self.assertEqual(len(t), 8)
        xs = [p[0] for tr in t for p in tr]
        self.assertAlmostEqual(min(xs), 100.0)
        self.assertAlmostEqual(max(xs), 300.0)
        self.assertEqual(len(S.rounded_rect(BOX, 0)), 4)

    def test_kappa_is_close_to_circle(self):
        self.assertLess(S.arc_error(100, S.KAPPA), 0.03)
        self.assertGreater(S.arc_error(100, 1.0), 5)

    def test_arrow_directions(self):
        for d, tip in (("right", (300, 150)), ("left", (100, 150)), ("down", (200, 250)), ("up", (200, 50))):
            anchors = [b for _a, b, _c in S.arrow(BOX, d)]
            self.assertEqual(len(anchors), 7)
            self.assertIn(tip, [(round(x), round(y)) for x, y in anchors], d)

    def test_checks(self):
        with self.assertRaises(S.ShapeError):
            S.polygon(BOX, 2)
        with self.assertRaises(S.ShapeError):
            S.star(BOX, 101, 50)
        with self.assertRaises(S.ShapeError):
            S.star(BOX, 5, 95)
        with self.assertRaises(S.ShapeError):
            S.rounded_rect((0, 0, 3, 100), 10)
        with self.assertRaises(S.ShapeError):
            S.arrow(BOX, "diagonal")
        with self.assertRaises(S.ShapeError):
            S.make("heart", BOX)
        with self.assertRaises(S.ShapeError):
            S.polygon(BOX, True)

    def test_describe(self):
        self.assertEqual(S.describe("star", BOX, 5), "星・先 5 つ（200×200）")
        self.assertEqual(S.describe("arrow", BOX, direction="up"), "矢印・上向き（200×200）")


if __name__ == "__main__":
    unittest.main()
