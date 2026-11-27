# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-8 の共通部品（gpm_core.seamless）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import seamless  # noqa: E402


def px(*vals):
    return b"".join(bytes([v, v, v, 255]) for v in vals)


class TestSeamless(unittest.TestCase):
    def test_seam(self):
        s = seamless.seam(px(10, 10, 200, 50), px(10, 20, 100, 50), 24)
        self.assertEqual((s.mean, s.peak, s.over, s.length, s.marks), (27.5, 100, 1, 4, bytes([0, 0, 1, 0])))

    def test_transparent_is_same(self):
        a = bytes([255, 0, 0, 0])
        b = bytes([0, 0, 255, 0])
        self.assertEqual(seamless.seam(a, b, 24).peak, 0)

    def test_samples(self):
        self.assertEqual(seamless.sample_positions(1), [])
        self.assertEqual(seamless.sample_positions(2), [0])
        self.assertEqual(seamless.sample_positions(10), list(range(9)))
        self.assertEqual(seamless.sample_positions(2000), list(range(1999)))
        p = seamless.sample_positions(1000, samples=32)
        self.assertEqual((len(p), p[0], p[-1]), (32, 0, 998))

    def test_inner_and_verdict(self):
        lines = [px(i * 2) for i in range(10)]                    # となり同士の差はいつも 2
        self.assertEqual(seamless.inner_mean(lambda i: lines[i], 10), 2.0)
        self.assertEqual(seamless.verdict(5.0, 2.0), "目立ちにくい")
        self.assertEqual(seamless.verdict(5.1, 2.0), "継ぎ目が目立つおそれ")

    def test_runs(self):
        self.assertEqual(seamless.runs(bytes([1, 1, 0, 1, 0, 0, 1])), [(0, 2), (3, 1), (6, 1)])
        self.assertEqual(seamless.runs(bytes(3)), [])

    def test_limits(self):
        seamless.check_tile_size(8, 2000)
        for w, h in ((7, 100), (100, 2001)):
            with self.assertRaises(ValueError):
                seamless.check_tile_size(w, h)
        for t in (0, 256, True, 2.0):
            with self.assertRaises(ValueError):
                seamless.check_threshold(t)


if __name__ == "__main__":
    unittest.main()
