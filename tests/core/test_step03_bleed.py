# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-53 塗り足しとトンボ（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import bleed as B
from gpm_core.safety import ImageTooLargeError


def img(w, h):
    """左上から番号をふった画素（R＝x、G＝y）。"""
    return b"".join(bytes((x, y, 0, 255)) for y in range(h) for x in range(w))


def at(px, W, x, y):
    i = (y * W + x) * 4
    return tuple(px[i:i + 4])


class Bleed(unittest.TestCase):
    def test_mm_px(self):
        self.assertEqual(B.mm_px(3, 350), 41)
        self.assertEqual(B.mm_px(3, 72), 9)
        self.assertAlmostEqual(B.px_mm(41, 350), 2.975, places=3)

    def test_pad(self):
        px = img(5, 4)
        m = B.pad(px, 5, 4, 2, "mirror")
        self.assertEqual(len(m), 9 * 8 * 4)
        self.assertEqual(at(m, 9, 2, 2), (0, 0, 0, 255))        # 元の左上
        self.assertEqual(at(m, 9, 1, 2), (0, 0, 0, 255))        # 鏡うつし：1 つ左は x=0
        self.assertEqual(at(m, 9, 0, 2), (1, 0, 0, 255))        # 2 つ左は x=1
        self.assertEqual(at(m, 9, 2, 0), (0, 1, 0, 255))        # 2 つ上は y=1
        e = B.pad(px, 5, 4, 2, "extend")
        self.assertEqual(at(e, 9, 0, 0), (0, 0, 0, 255))
        self.assertEqual(at(e, 9, 8, 7), (4, 3, 0, 255))
        c = B.pad(px, 5, 4, 2, "color", (9, 9, 9, 255))
        self.assertEqual(at(c, 9, 0, 0), (9, 9, 9, 255))
        self.assertEqual(at(c, 9, 6, 5), (4, 3, 0, 255))
        with self.assertRaises(B.BleedError):
            B.pad(px, 5, 4, 5, "mirror")
        with self.assertRaises(B.BleedError):
            B.pad(px, 5, 4, 1, "blur")

    def test_plan_and_marks(self):
        p = B.make_plan(1240, 1748, 300, 3, "jp")
        self.assertEqual((p.b, p.m, p.t), (35, 118, 1))
        self.assertEqual((p.W, p.H), (1240 + 2 * 153, 1748 + 2 * 153))
        rects = B.mark_rects(p)
        self.assertEqual(len(rects), 16 + 8)
        bx, by, bw, bh = p.bleed_box
        for x, y, w, h in rects:                       # どの線も、塗り足しの中に入らない
            self.assertTrue(x + w <= bx or x >= bx + bw or y + h <= by or y >= by + bh, (x, y, w, h))
        n = B.make_plan(1240, 1748, 300, 3, "none")
        self.assertEqual((n.m, n.W), (0, 1310))
        self.assertEqual(B.mark_rects(n), [])

    def test_refuse(self):
        for args in ((100, 100, 300, 0.2, "jp"), (100, 100, 2000, 3, "jp"), (100, 100, 300, 3, "us"),
                     (100, 100, True, 3, "jp"), (20, 20, 1200, 3, "jp")):
            with self.assertRaises(B.BleedError):
                B.make_plan(*args)
        with self.assertRaises(ImageTooLargeError):
            B.make_plan(29000, 29000, 1200, 10, "jp")

    def test_notes(self):
        self.assertIn("72dpi", B.dpi_note(72, 350))
        self.assertIsNone(B.dpi_note(350, 350))
        sx, sy, left = B.naive_scale(1240, 1748, 35, 59)
        self.assertGreater(sx, sy)
        self.assertLess(left, 59)
        W, H = 4, 3
        px = b"\xff\xff\xff" * W + b"\xff\xff\xff\x00\x00\x00\x00\x00\x00\xff\xff\xff" + b"\x00\x00\x00" * W
        self.assertAlmostEqual(B.white_share(px, W, H, (1, 1, 2, 1)), 6 / 10)
        self.assertEqual(len(B.describe(B.make_plan(100, 100, 300, 3, "jp"), "mirror", "jp")), 4)


if __name__ == "__main__":
    unittest.main()
