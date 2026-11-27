# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-21 ワープテキスト（core.warptext）の単体テスト。GIMP なしで動く
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import warptext as W  # noqa: E402


def corner(x, y):
    return ((x, y), (x, y), (x, y))


BAR = [corner(0, 0), corner(200, 0), corner(200, 20), corner(0, 20)]      # 横長の棒（まっすぐな辺だけ）


def bez(p0, p1, p2, p3, t):
    s = 1 - t
    return tuple(s ** 3 * a + 3 * s * s * t * b + 3 * s * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3))


class Subdivide(unittest.TestCase):
    def test_shape_is_kept(self):
        curve = [((0, 0), (0, 0), (30, -40)), ((70, -40), (100, 0), (100, 0))]
        fine = W.subdivide(curve, False, step=5)
        self.assertGreater(len(fine), 10)
        for t in (0.1, 0.37, 0.5, 0.81):          # 元の曲線の点が、切ったあとの点の近くにある
            p = bez((0, 0), (30, -40), (70, -40), (100, 0), t)
            self.assertLess(min(math.dist(p, a[1]) for a in fine), 3.0)
        self.assertEqual(fine[0][1], (0, 0))
        self.assertEqual(fine[-1][1], (100, 0))

    def test_closed_shape(self):
        fine = W.subdivide(BAR, True)
        self.assertGreaterEqual(len(fine), 2 * (200 + 20) / W.STEP)
        self.assertTrue(all(len(t) == 3 for t in fine))
        self.assertEqual(W.flatten(W.triplets(W.flatten(fine))), W.flatten(fine))


class Warp(unittest.TestCase):
    def test_arch_lifts_middle_and_bends_long_edges(self):
        out, box, new = W.warp_strokes([(BAR, True)], "arch", 50)
        self.assertEqual(box, (0, 0, 200, 20))
        top_mid = min(a[1][1] for a in out[0][0] if abs(a[1][0] - 100) < 4)
        self.assertAlmostEqual(top_mid, -10, delta=0.5)        # 高さ 20 の 50%
        self.assertAlmostEqual(new[1], -10, delta=0.5)

    def test_arc_fans_out_and_keeps_baseline_length(self):
        out, _b, _n = W.warp_strokes([(BAR, True)], "arc", 100)
        left = W.warp_point((0, 20), (0, 0, 200, 20), "arc", 1.0)
        left_top = W.warp_point((0, 0), (0, 0, 200, 20), "arc", 1.0)
        lean = math.degrees(math.atan2(left_top[0] - left[0], left[1] - left_top[1]))
        self.assertAlmostEqual(abs(lean), 90, delta=0.5)      # 半円の端では、縦の線が横を向く
        r0 = 200 / math.pi
        bottom = [W.warp_point((x, 20), (0, 0, 200, 20), "arc", 1.0) for x in range(0, 201, 10)]
        length = sum(math.dist(a, b) for a, b in zip(bottom, bottom[1:]))
        self.assertAlmostEqual(length, 200, delta=1.0)
        self.assertAlmostEqual(math.dist(bottom[0], (100, 20 + r0)), r0, delta=1e-6)

    def test_flag_bulge_and_zero(self):
        box = (0, 0, 200, 20)
        self.assertAlmostEqual(W.warp_point((50, 0), box, "flag", 1.0)[1], -10)
        self.assertAlmostEqual(W.warp_point((150, 0), box, "flag", 1.0)[1], 10)
        self.assertAlmostEqual(W.warp_point((100, 0), box, "bulge", 1.0)[1], -10)
        for s in W.STYLES:
            self.assertEqual(tuple(round(v, 9) for v in W.warp_point((37, 5), box, s, 0.0)), (37, 5))

    def test_limits(self):
        for bad in (101, -101, True, "50", float("nan")):
            with self.assertRaises(W.WarpError):
                W.warp_strokes([(BAR, True)], "arch", bad)
        with self.assertRaises(W.WarpError):
            W.warp_strokes([(BAR, True)], "twist", 10)
        with self.assertRaises(W.WarpError):
            W.warp_strokes([], "arch", 10)
        with self.assertRaises(W.WarpError):
            W.triplets([1, 2, 3])
        huge = [corner(0, 0), corner(10_000_000, 0), corner(10_000_000, 10), corner(0, 10)]
        with self.assertRaises(W.WarpError):                   # 点が多すぎる（1 つの辺は 64 までに切るが、形が 2000 あると 20 万を超える）
            W.warp_strokes([(huge, True)] * 2000, "arch", 10)


if __name__ == "__main__":
    unittest.main()
