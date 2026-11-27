# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-9 遠近法に沿って貼る：perspective（AI ではない手元の計算。ネットなし）
import itertools, math, unittest
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import perspective as P
from gpm_core.safety import ImageTooLargeError

QUAD = [(80, 40), (300, 60), (290, 200), (70, 260)]


class Order(unittest.TestCase):
    def test_any_order_gives_same_corners(self):
        for perm in itertools.permutations(QUAD):
            self.assertEqual(P.order_corners(list(perm)), QUAD)

    def test_diamond_does_not_turn_90(self):
        # 45 度近く回したひし形。x＋y の小さい点（左の点）を左上にすると、ポスターが 90 度回っていた
        d = [(200, 50), (350, 150), (200, 250), (50, 150)]
        for perm in itertools.permutations(d):
            self.assertEqual(P.order_corners(list(perm)), d)

    def test_rotated_and_stretched_keep_upright(self):
        import math
        for sx in (0.5, 0.7, 1.0, 1.5, 2.0):
            for w, h in ((100, 100), (100, 80), (80, 100), (300, 100)):
                for th in range(-40, 41, 5):
                    t = math.radians(th)
                    q = [(500 + sx * (x * math.cos(t) - y * math.sin(t)), 500 + x * math.sin(t) + y * math.cos(t))
                         for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
                    got = P.order_corners(q[::-1])
                    for a, b in zip(got, q):
                        self.assertAlmostEqual(a[0], b[0], msg=(sx, w, h, th))
                        self.assertAlmostEqual(a[1], b[1], msg=(sx, w, h, th))

    def test_gimp_order_is_ul_ur_ll_lr(self):
        self.assertEqual(P.gimp_args(QUAD), (80, 40, 300, 60, 70, 260, 290, 200))

    def test_needs_four_finite_points(self):
        with self.assertRaises(P.PerspectiveError):
            P.order_corners(QUAD[:3])
        with self.assertRaises(P.PerspectiveError):
            P.order_corners(QUAD[:3] + [(float("nan"), 1.0)])


class Check(unittest.TestCase):
    def test_good(self):
        P.check_quad(QUAD, 400, 300)

    def test_refused(self):
        bad = {"へこみ": [(80, 40), (300, 60), (150, 120), (70, 260)],
               "遠い点": [(80, 40), (300, 60), (290, 200), (-2000, 260)],
               "つぶれ": [(50, 100), (350, 95), (350, 105), (70, 101)],
               "小さい": [(10, 10), (12, 10), (12, 12), (10, 12)],
               "一直線": [(0, 0), (100, 0), (200, 0), (50, 100)]}
        for name, pts in bad.items():
            with self.assertRaises(P.PerspectiveError, msg=name):
                P.check_quad(P.order_corners(pts), 400, 300)

    def test_size_limit(self):
        q = [(0, 0), (40000, 0), (40000, 20000), (0, 20000)]
        with self.assertRaises(ImageTooLargeError):
            P.check_quad(q, 30000, 20000)


class Homography(unittest.TestCase):
    def test_corners_map_exactly(self):
        h = P.homography(P.rect(100, 80), QUAD)
        for (x, y), (u, v) in zip(P.rect(100, 80), QUAD):
            pu, pv = P.project(h, x, y)
            self.assertAlmostEqual(pu, u, places=6)
            self.assertAlmostEqual(pv, v, places=6)

    def test_degenerate(self):
        with self.assertRaises(P.PerspectiveError):
            P.homography(P.rect(10, 10), [(0, 0), (1, 0), (2, 0), (3, 0)])

    def test_bbox_error(self):
        self.assertAlmostEqual(P.bbox_fit_error(QUAD), math.hypot(10, 60), places=6)
        self.assertEqual(P.bbox_fit_error(P.rect(5, 5)), 0)


if __name__ == "__main__":
    unittest.main()
