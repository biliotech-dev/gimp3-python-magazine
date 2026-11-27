# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-45 フキダシと縦書きのセリフ（GIMP なし）。"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import balloon as B  # noqa: E402


class TestBalloon(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(B.lines_of("こんにちは／元気？"), ["こんにちは", "元気？"])
        self.assertEqual(B.lines_of("あ\n\nい／ "), ["あ", "い"])
        for bad in ("", "／／", "あ" * 121, "／".join("あ" * 9), "あ\u202eい", None, 3):
            with self.assertRaises(B.BalloonError, msg=repr(bad)):
                B.lines_of(bad)

    def test_box_corners_inside(self):
        b = B.balloon_box(400, 300, 120, 200, 40, "ellipse")
        tx, ty = 400 - 60, 300 - 100
        for x, y in ((tx, ty), (tx + 120, ty), (tx, ty + 200), (tx + 120, ty + 200)):
            self.assertTrue(B.inside_ellipse(x, y, b), (x, y))
        same = B.Box(tx, ty, 120, 200)                     # 文字の四角と同じ大きさの楕円
        self.assertFalse(B.inside_ellipse(tx + 2, ty + 2, same))
        box = B.balloon_box(400, 300, 120, 200, 40, "box")
        self.assertEqual((box.w, box.h), (120 + 24, 200 + 24))
        with self.assertRaises(B.BalloonError):
            B.balloon_box(0, 0, 10, 10, 40, "star")

    def test_tail(self):
        b = B.Box(100, 100, 200, 300)
        self.assertEqual(B.tail_points(b, "none", 40), [])
        p = B.tail_points(b, "down-left", 40)
        self.assertLess(p[4], 200)                          # 先は左
        self.assertGreater(p[5], 400)                       # 先は下の辺より下
        self.assertLess(p[1], 400)                          # 付け根は楕円の中
        o = B.outer(b, p)
        self.assertGreaterEqual(o.y + o.h, math.ceil(p[5]))
        self.assertTrue(B.off_image(o, 300, 400))
        with self.assertRaises(B.BalloonError):
            B.tail_points(b, "up", 40)

    def test_misc(self):
        self.assertEqual(B.line_px(40), 2)
        self.assertEqual(B.line_px(400), 20)
        self.assertEqual(B.line_px(40, 5), 5)
        for bad in (21, -1, True, 2.5):
            with self.assertRaises(B.BalloonError):
                B.line_px(40, bad)
        for bad in (7, 401, 40.0, True):
            with self.assertRaises(B.BalloonError):
                B.check_size(bad)
        self.assertEqual(B.layer_name(["こんにちは", "元気ですか、先生"]), "フキダシ：こんにちは元気ですか、先…")


if __name__ == "__main__":
    unittest.main()
