# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-10 の共通部品（gpm_core.shotframe）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import shotframe  # noqa: E402
from gpm_core.shotframe import FrameError  # noqa: E402


class TestPlan(unittest.TestCase):
    def test_default(self):
        p = shotframe.make_plan(640, 400)
        self.assertEqual((p.width, p.height, p.x, p.y, p.win_h, p.bar, p.shadow_dy), (768, 556, 64, 64, 420, 20, 8))
        self.assertEqual([d[3] for d in p.dots], list(shotframe.DOT_COLORS))
        self.assertTrue(all(p.x < d[0] and d[0] + d[2] < p.x + p.win_w for d in p.dots))

    def test_bar_height(self):
        self.assertEqual([shotframe.bar_height(w) for w in (100, 1200, 1920, 4000)], [20, 32, 51, 56])

    def test_ratio_adds_only(self):
        for ratio, (rw, rh) in [("1:1", (1, 1)), ("4:5", (4, 5)), ("16:9", (16, 9))]:
            for w, h in [(640, 400), (300, 900), (1920, 1080)]:
                with self.subTest(ratio=ratio, w=w, h=h):
                    a = shotframe.make_plan(w, h)
                    p = shotframe.make_plan(w, h, ratio=ratio)
                    self.assertGreaterEqual(p.width, a.width)
                    self.assertGreaterEqual(p.height, a.height)
                    self.assertLess(abs(p.width * rh - p.height * rw), max(rw, rh))
                    self.assertGreaterEqual(p.x, 0)
                    self.assertLessEqual(p.y + p.win_h + p.shadow_dy, p.height)

    def test_none_and_small(self):
        p = shotframe.make_plan(640, 400, frame="none")
        self.assertEqual((p.bar, p.dots, p.win_h), (0, [], 400))
        s = shotframe.make_plan(40, 30, radius=40)
        self.assertEqual((s.radius, s.dots), (10, []))

    def test_limits(self):
        for kw in [{"frame": "mac"}, {"ratio": "3:2"}, {"padding": 401}, {"radius": -1}, {"shadow": 81},
                   {"padding": True}, {"shadow": 2.5}]:
            with self.subTest(kw=kw), self.assertRaises(FrameError):
                shotframe.make_plan(640, 400, **kw)
        with self.assertRaises(FrameError):
            shotframe.make_plan(8001, 10)
        with self.assertRaises(FrameError):
            shotframe.make_plan(300, 8000, ratio="16:9", padding=400)

    def test_colors(self):
        self.assertEqual(shotframe.check_colors("#6EA8FE", "#b197fc"), ("#6EA8FE", "#b197fc"))
        for bad in ["red", "#12345", "=1+1", None]:
            with self.subTest(bad=bad), self.assertRaises(FrameError):
                shotframe.check_colors(bad, "#000000")


if __name__ == "__main__":
    unittest.main()
