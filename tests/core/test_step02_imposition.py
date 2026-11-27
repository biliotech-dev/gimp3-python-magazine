# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-22（名刺・カードの面付け）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import imposition as I  # noqa: E402
from gpm_core.imposition import ImpositionError  # noqa: E402


class Plan(unittest.TestCase):
    def test_a4_10(self):
        p = I.make_plan()
        self.assertEqual((p.cols, p.rows, p.count), (2, 5, 10))
        self.assertEqual((p.left, p.right, p.top, p.bottom), (14.0, 14.0, 11.0, 11.0))
        self.assertEqual(p.slots[1].x, 105.0)
        self.assertEqual(p.slots[2].y, 66.0)

    def test_gap(self):
        p = I.make_plan(gap_x=4, gap_y=2)
        self.assertEqual((p.cols, p.rows), (2, 5))
        self.assertAlmostEqual(p.left, (210 - 186) / 2)
        self.assertAlmostEqual(p.top, (297 - 283) / 2)

    def test_fit(self):
        self.assertEqual(I.fit(210, 91, 0, 5), 2)
        self.assertEqual(I.fit(297, 55, 0, 5), 5)
        self.assertEqual(I.fit(297, 55, 0, 11), 5)    # ちょうど入る
        self.assertEqual(I.fit(297, 55, 0, 11.1), 4)
        self.assertEqual(I.fit(50, 91, 0, 0), 0)

    def test_manual(self):
        p = I.make_plan(left=2.0, top=11.0)
        self.assertEqual(I.in_printer_margin(p), [1, 3, 5, 7, 9])
        with self.assertRaises(ImpositionError):
            I.make_plan(left=100.0)                   # はみ出す

    def test_center_is_safe(self):
        self.assertEqual(I.in_printer_margin(I.make_plan()), [])

    def test_naive(self):
        n = I.plan_naive()
        self.assertEqual((n.left, n.top, n.right, n.bottom), (0.0, 0.0, 28.0, 22.0))

    def test_portrait_card(self):
        self.assertEqual(I.make_plan(card_w=55, card_h=91).count, 9)

    def test_refuse(self):
        for kw in ({"sheet": "hagaki"}, {"card_w": 19}, {"gap_x": -1}, {"printer_margin": 21},
                   {"sheet": "b5", "card_w": 200, "card_h": 200}, {"sheet": "a3", "card_w": 20, "card_h": 20}):
            with self.assertRaises((ImpositionError, ValueError)):
                I.make_plan(**kw)

    def test_describe(self):
        self.assertIn("2×5＝10 面", I.describe(I.make_plan()))


class Picture(unittest.TestCase):
    def test_rotation(self):
        self.assertTrue(I.needs_rotation(650, 1075, 91, 55))
        self.assertFalse(I.needs_rotation(1075, 650, 91, 55))
        self.assertFalse(I.needs_rotation(800, 800, 91, 55))   # 正方形は回さない
        self.assertTrue(I.needs_rotation(1075, 650, 55, 91))

    def test_placed_no_stretch(self):
        self.assertEqual(I.placed(800, 800, 1075, 650), (212, 0, 650, 650))
        x, y, w, h = I.placed(1075, 650, 1075, 650)
        self.assertEqual((x, y, w, h), (0, 0, 1075, 650))
        with self.assertRaises(ImpositionError):
            I.placed(0, 10, 10, 10)

    def test_stretch_naive(self):
        sx, sy = I.stretch_naive(650, 1075, 1075, 650)
        self.assertAlmostEqual(sx, 1075 / 650)
        self.assertAlmostEqual(sy, 650 / 1075)

    def test_aspect(self):
        self.assertLess(I.aspect_off(1075, 650, 91, 55), I.ASPECT_TOL)
        self.assertGreater(I.aspect_off(800, 800, 91, 55), I.ASPECT_TOL)

    def test_dpi(self):
        self.assertAlmostEqual(I.image_dpi(1075, 650, 91, 55), 300.05, places=1)
        self.assertAlmostEqual(I.image_dpi(430, 260, 91, 55), 120.02, places=1)

    def test_safe(self):
        # 1075x650px で 91×55mm。右下に 1.4mm まで寄った四角
        d = I.outside_safe((820, 600, 230, 34), 1075, 650, 91, 55)
        self.assertAlmostEqual(d, 16 * 55 / 650, places=3)
        self.assertIsNone(I.outside_safe((80, 120, 500, 100), 1075, 650, 91, 55))
        self.assertIsNone(I.outside_safe((0, 0, 1075, 650), 1075, 650, 91, 55, 0))
        self.assertEqual(I.outside_safe((-5, 0, 10, 10), 1075, 650, 91, 55), 0.0)
        with self.assertRaises(ValueError):
            I.outside_safe((0, 0, 1, 1), 10, 10, 91, 55, 11)


class Marks(unittest.TestCase):
    def test_marks(self):
        m = I.marks(I.make_plan())
        # 縦の線：x が 14・105・196 の 3 本 × 上下、横の線：y が 6 本 × 左右
        self.assertEqual(len(m), 3 * 2 + 6 * 2)
        self.assertIn((14.0, 5.0, 14.0, 10.0), m)
        self.assertIn((197.0, 11.0, 202.0, 11.0), m)

    def test_no_room(self):
        p = I.make_plan(printer_margin=0, top=0.0, left=0.0)
        self.assertFalse(any(y0 < 0 or x0 < 0 for x0, y0, _x1, _y1 in I.marks(p)))

    def test_scale_bar(self):
        self.assertEqual(I.scale_bar(I.make_plan()), (34.5, 291.5, 50.0))
        self.assertIsNone(I.scale_bar(I.make_plan(card_w=55, card_h=91)))

    def test_slot_px_touch(self):
        p = I.make_plan()
        a, b = I.slot_px(p.slots[0], 350), I.slot_px(p.slots[1], 350)
        self.assertEqual(a[0] + a[2], b[0])                       # となりと、すき間も重なりもない

    def test_pdf_mm(self):
        self.assertEqual(I.pdf_page_mm([0, 0, 595.275591, 841.889764]), (210.0, 297.0))

    def test_page_px(self):
        self.assertEqual(I.page_px(I.make_plan(), 350), (2894, 4093))
        with self.assertRaises(ValueError):
            I.page_px(I.make_plan(), 72)


if __name__ == "__main__":
    unittest.main()
