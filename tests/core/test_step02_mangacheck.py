# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-14 の共通部品（gpm_core.mangacheck）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import mangacheck as m  # noqa: E402
from gpm_core.mangacheck import MangaError  # noqa: E402


def rgb(*px):
    return bytes(v for p in px for v in p)


K, Wh = (0, 0, 0), (255, 255, 255)


class TestScan(unittest.TestCase):
    def test_black_white_only(self):
        s = m.Scan(2, 2)
        s.add_rows(rgb(K, Wh, Wh, K), 0)
        self.assertEqual((s.black, s.white, s.gray, s.color), (2, 2, 0, 0))
        self.assertEqual(s.verdict(), "白と黒だけ")
        self.assertEqual(s.runs(), [])

    def test_gray_and_color(self):
        s = m.Scan(3, 1)
        s.add_rows(rgb((128, 128, 128), (250, 10, 10), Wh), 0)
        self.assertEqual((s.black, s.white, s.gray, s.color), (0, 1, 1, 1))
        self.assertEqual(s.verdict(), "グレーと色がある")

    def test_tolerance(self):
        row = rgb((10, 10, 10), (245, 245, 245), (128, 128, 128), (250, 245, 250))
        s0, s16 = m.Scan(4, 1, 0), m.Scan(4, 1, 16)
        s0.add_rows(row, 0)
        s16.add_rows(row, 0)
        self.assertEqual((s0.gray, s0.color), (3, 1))
        self.assertEqual((s16.black, s16.white, s16.gray, s16.color), (1, 2, 1, 0))

    def test_cells_and_runs(self):
        w, h = 200, 100
        data = bytearray(rgb(*([Wh] * (w * h))))
        for x, y in ((10, 10), (60, 10), (195, 60), (10, 98)):     # マス (0,0)・(1,0)・(4,1)・(0,2)
            i = (y * w + x) * 3
            data[i:i + 3] = b"\x80\x80\x80"
        s = m.Scan(w, h)
        s.add_rows(bytes(data[:50 * w * 3]), 0)                     # 2 回に分けて渡しても同じ
        s.add_rows(bytes(data[50 * w * 3:]), 50)
        self.assertEqual(s.cells, {(0, 0), (1, 0), (4, 1), (0, 2)})
        self.assertEqual(s.runs(), [(0, 0, 96, 48), (192, 48, 8, 48), (0, 96, 48, 4)])   # 端では短くする

    def test_bad_input(self):
        with self.assertRaises(MangaError):
            m.Scan(2, 1).add_rows(b"\x00" * 5, 0)
        for bad in (-1, 33, True, 1.0):
            with self.assertRaises(MangaError):
                m.check_tol(bad)


class TestText(unittest.TestCase):
    def test_share_never_shows_zero(self):
        self.assertEqual(m.share(0, 100), "0%")
        self.assertEqual(m.share(1, 1_000_000), "0.01% 未満")
        self.assertEqual(m.share(1, 4), "25.00%")

    def test_dpi(self):
        self.assertIsNone(m.dpi_note(599.9988))
        self.assertIsNone(m.dpi_note(1200))
        self.assertIn("350dpi", m.dpi_note(350.012))
        self.assertIn("分かりません", m.dpi_note(None))


if __name__ == "__main__":
    unittest.main()
