# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-17 入稿前チェック（core.preflight）の単体テスト。GIMP なしで動く。"""
import sys
import unittest
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import preflight as P


def px(r, g, b, a=255):
    return r | g << 8 | b << 16 | a << 24


def picture(w, h, band, outer, inner):
    arr = array("I", [inner] * (w * h))
    for y in range(h):
        for x in range(w):
            if x < band or y < band or x >= w - band or y >= h - band:
                arr[y * w + x] = outer
    return arr


class Size(unittest.TestCase):
    def test_effective_ppi(self):
        # はがき 100×148mm ＋ 塗り足し 3mm = 106×154mm を 350ppi で
        w, h = round(106 / 25.4 * 350), round(154 / 25.4 * 350)
        items, band = P.size_items("hagaki", w, h, 72, 3, 350)
        marks = {it.label: it.mark for it in items}
        self.assertEqual(marks["解像度"], "○")
        self.assertEqual(marks["画像に書かれた解像度"], "△")          # 72ppi と書かれている
        self.assertEqual(marks["大きさと塗り足し"], "○")
        self.assertEqual(band, 41)
        items, _ = P.size_items("hagaki", w // 2, h // 2, 350, 3, 350)
        self.assertEqual(items[0].mark, "×")

    def test_no_bleed_and_wrong_ratio(self):
        w, h = round(100 / 25.4 * 350), round(148 / 25.4 * 350)
        items, _ = P.size_items("hagaki", w, h, 350, 3, 350)
        self.assertIn("塗り足しがありません", [it.text for it in items if it.label == "大きさと塗り足し"][0])
        items, _ = P.size_items("hagaki", 1000, 1000, 350, 3, 350)
        self.assertIn("縦横の比が合いません", [it.text for it in items if it.label == "大きさと塗り足し"][0])
        _w, _h, landscape = P.target_mm("a4", 4000, 3000, 3)
        self.assertTrue(landscape)

    def test_limits(self):
        with self.assertRaises(P.PreflightError):
            P.target_mm("letter", 10, 10, 3)
        with self.assertRaises(P.PreflightError):
            P.target_mm("a4", 10, 10, 6)
        with self.assertRaisesRegex(P.PreflightError, "4,000 万"):
            P.check_pixels(8000, 6000)


class Edges(unittest.TestCase):
    def test_white_band_and_clear(self):
        blue = px(40, 60, 220)
        good = P.edge_items(picture(60, 40, 5, blue, blue), 60, 40, 5)
        self.assertEqual([it.mark for it in good], ["○", "○"])
        white = P.edge_items(picture(60, 40, 5, P.WHITE, blue), 60, 40, 5)
        self.assertEqual(white[1].mark, "△")
        near = picture(400, 300, 40, P.WHITE, blue)        # 帯 41px のうち 1px 内側から塗ってある
        self.assertEqual(P.edge_items(near, 400, 300, 41)[1].mark, "△")
        clear_band = P.edge_items(picture(60, 40, 5, 0, blue), 60, 40, 5)
        self.assertEqual([it.mark for it in clear_band], ["×", "△"])
        hole = picture(60, 40, 5, blue, blue)
        hole[20 * 60 + 30] = px(0, 0, 0, 0)
        self.assertEqual(P.edge_items(hole, 60, 40, 5)[0].mark, "×")
        self.assertEqual(P.edge_items(hole, 60, 40, 0)[1].mark, "－")


class Ink(unittest.TestCase):
    def test_tac(self):
        hist = P.histogram(array("I", [px(0, 0, 0)] * 3 + [px(255, 255, 255)] * 7 + [px(9, 9, 9, 0)]))
        self.assertEqual(hist, {0: 3, 0xFFFFFF: 7})
        fake = lambda rgb: (0.72, 0.68, 0.67, 0.89) if rgb == (0, 0, 0) else (0, 0, 0, 0)
        item = P.tac_items(hist, fake, 280, "SWOP")[0]
        self.assertEqual(item.mark, "×")
        self.assertIn("296%", item.text)
        self.assertIn("3（30.0%）", item.text)
        self.assertEqual(P.tac_items(hist, fake, 300)[0].mark, "○")
        self.assertEqual(P.tac_items(hist, None, 300)[0].mark, "－")

    def test_summary(self):
        items = [P.Item("○", "a", ""), P.Item("×", "b", ""), P.Item("－", "c", "")]
        self.assertEqual(P.summary(items), "直すところ × 1・見てほしいところ △ 0・目安を満たす ○ 1・測れない － 1")
        self.assertEqual(P.lines(items)[-1], P.NOTE)


if __name__ == "__main__":
    unittest.main()
