# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-6 の共通部品（gpm_core.gradfilter）のテスト（GIMP なしで動く）。"""
import math
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import gradfilter as g  # noqa: E402


class TestGradFilter(unittest.TestCase):
    def test_linear_points(self):
        self.assertEqual(g.linear_points(1200, 800, "top", 50), (0, 0, 0, 400))
        self.assertEqual(g.linear_points(1200, 800, "bottom", 30), (0, 800, 0, 560))
        self.assertEqual(g.linear_points(1200, 800, "left", 25), (0, 0, 300, 0))
        self.assertEqual(g.linear_points(1200, 800, "right", 100), (1200, 0, 0, 0))
        for edge, length in (("middle", 50), ("top", 4), ("top", 101), ("top", True), ("top", 50.0)):
            with self.assertRaises(ValueError):
                g.linear_points(1200, 800, edge, length)

    def test_radial_points(self):
        x, y, x2, y2 = g.radial_points(1200, 800, 50, 50, 100)
        self.assertEqual((x, y, y2), (600, 400, 400))
        self.assertAlmostEqual(x2 - x, math.hypot(1200, 800) / 2)
        for args in ((-1, 50, 100), (50, 101, 100), (50, 50, 4), (50, 50, 201)):
            with self.assertRaises(ValueError):
                g.radial_points(1200, 800, *args)

    def test_kind_and_name(self):
        g.check_kind("exposure", -30)
        for kind, s in (("invert", 10), ("blur", 10), ("brightness", 0), ("brightness", 101)):
            with self.assertRaises(ValueError):
                g.check_kind(kind, s)
        self.assertEqual(g.layer_name("linear", "brightness", -40), "段階フィルター：明るさ -40（上から 50%）")
        self.assertEqual(g.layer_name("radial", "exposure", -30, inside=True), "円形フィルター：露出 -30（内側・半径 100%）")
        with self.assertRaises(ValueError):
            g.layer_name("star", "brightness", 10)


if __name__ == "__main__":
    unittest.main()
