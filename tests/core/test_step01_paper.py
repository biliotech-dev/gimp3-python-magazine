# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-13・1-14 の共通部品（gpm_core.paper）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import paper  # noqa: E402


class TestPaperSize(unittest.TestCase):
    def test_paper_px(self):
        self.assertEqual(paper.paper_px("a4", False, 300), (2480, 3508))
        self.assertEqual(paper.paper_px("a4", True, 300), (3508, 2480))
        self.assertEqual(paper.paper_px("b5", False, 300), (2150, 3035))
        self.assertEqual(paper.paper_px("hagaki", False, 300), (1181, 1748))

    def test_rejects(self):
        for dpi in (72, 149, 601, 300.0, True, "300"):
            with self.assertRaises(ValueError):
                paper.check_dpi(dpi)
        with self.assertRaises(ValueError):
            paper.paper_mm("letter")
        for v in (float("nan"), float("inf"), -1, 31, "5", True):
            with self.assertRaises(ValueError):
                paper.check_mm("マス", v, 3, 30)

    def test_line_px(self):
        self.assertEqual(paper.line_px(0.2, 300), 2)
        self.assertEqual(paper.line_px(0.4, 300), 5)
        self.assertEqual(paper.line_px(0.1, 150), 1)     # どんなに細くても 1px


class TestPositions(unittest.TestCase):
    def test_no_drift(self):
        # 1マスずつ丸めて足すと、150dpi・5mm で 55 マス先が 26px（約4.4mm）ずれる
        naive = round(5 * 150 / 25.4) * 55
        right = paper.positions(0, 5, 56, 150)[-1]
        self.assertEqual((naive, right), (1650, 1624))
        self.assertEqual(paper.px(275, 150), right)

    def test_fit_count(self):
        self.assertEqual(paper.fit_count(190, 5), 38)
        self.assertEqual(paper.fit_count(15, 5), 3)       # ちょうど割り切れるとき
        with self.assertRaises(ValueError):
            paper.fit_count(10, 0)


class TestSheets(unittest.TestCase):
    def test_grid(self):
        s = paper.grid_sheet("a4", False, 300, 10, 5, 0.2, 0)
        self.assertEqual((s.columns, s.rows), (38, 55))
        self.assertEqual(len(s.thin) + len(s.bold), 39 + 56)
        self.assertEqual(len(s.bold), 4)                  # 外枠だけ
        b = paper.grid_sheet("a4", False, 300, 10, 5, 0.2, 2)
        self.assertEqual(len(b.bold), 20 + 29)            # 縦 0,2,…,38／横 0,2,…,54 と下の外枠 55

    def test_centered(self):
        s = paper.grid_sheet("a4", False, 300, 10, 5, 0.2, 0)
        left = s.area.x
        right = s.width - (s.area.x + s.area.w)
        self.assertLessEqual(abs(left - right), 1)        # 余りは左右に半分ずつ

    def test_genkou(self):
        self.assertAlmostEqual(paper.genkou_cell_mm(297, 210, 10), 9.5)
        g = paper.genkou_sheet("a4", True, 300, 10, 0.2)
        self.assertEqual(len(g.thin), 20 * (2 + 21))
        self.assertEqual(len(g.bold), 6)
        with self.assertRaises(ValueError):
            paper.genkou_cell_mm(100, 148, 40)

    def test_masu_and_limit(self):
        m = paper.masu_sheet("a4", False, 300, 10, 15, 0.2)
        self.assertEqual((m.columns, m.rows), (12, 18))
        self.assertGreater(len(m.dots), 0)
        with self.assertRaises(ValueError):
            paper.masu_sheet("a3", False, 600, 10, 3, 0.2)

    def test_ruled(self):
        r = paper.ruled_sheet("b5", False, 300, 15, 8, 0.2)
        self.assertEqual(r.rows, 28)
        self.assertEqual(len(r.thin), 29)
        self.assertEqual(r.thin[0].x, paper.px(15, 300) - 1)

    def test_clip(self):
        self.assertEqual(paper.clip(paper.Rect(-5, -5, 10, 10), 100, 100), paper.Rect(0, 0, 5, 5))
        self.assertIsNone(paper.clip(paper.Rect(200, 0, 10, 10), 100, 100))


class TestCard(unittest.TestCase):
    def test_plan(self):
        c = paper.card_plan(False, 300, 3, 5)
        self.assertEqual((c.width, c.height), (1251, 1818))
        self.assertEqual(c.trim, paper.Rect(35, 35, 1181, 1748))
        self.assertEqual(c.safe, paper.Rect(94, 94, 1063, 1630))
        n = paper.card_plan(True, 300, 0, 0)
        self.assertEqual((n.width, n.height), (1748, 1181))
        for bad in (dict(bleed_mm=6), dict(safe_mm=-1), dict(bleed_mm=float("nan"))):
            args = dict(landscape=False, dpi=300, bleed_mm=3, safe_mm=5)
            args.update(bad)
            with self.assertRaises(ValueError):
                paper.card_plan(**args)

    def test_cover_contain(self):
        self.assertEqual(paper.cover_size(1200, 800, 1251, 1818), (2727, 1818, -738, 0))
        w, h, x, y = paper.contain_size(600, 800, 1630, 1063)
        self.assertEqual((w, h), (797, 1063))
        self.assertEqual(paper.cover_size(1000, 1000, 1000, 1000), (1000, 1000, 0, 0))
        with self.assertRaises(ValueError):
            paper.cover_size(0, 10, 10, 10)


if __name__ == "__main__":
    unittest.main()
