# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-48 服のサイズ表と採寸図（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import sizechart as S

CSV = "サイズ,着丈,身幅,肩幅,袖丈\nS,66,49,44,19\nM,70,52,47,20.5\nL,７４,55cm,50,-\n"


class SizeChartTest(unittest.TestCase):
    def test_parse(self):
        t = S.parse_table(CSV, "tshirt")
        self.assertEqual(t.sizes, ["S", "M", "L"])
        self.assertEqual(t.values["L"], {"着丈": 74.0, "身幅": 55.0, "肩幅": 50.0, "袖丈": None})
        self.assertEqual(S.pick_size(t, ""), "M")
        self.assertEqual([x for _, x in S.drawn_dims(t, "L")], ["着丈 74", "身幅 55", "肩幅 50"])
        self.assertEqual(S.cells(t)[2], ["M", "70", "52", "47", "20.5"])
        self.assertIn("★M：着丈 70　身幅 52　肩幅 47　袖丈 20.5", S.describe(t, "M"))

    def test_values(self):
        self.assertEqual(S.value_naive("nan") != S.value_naive("nan"), True)
        self.assertEqual(S.value_naive("1e3"), 1000.0)
        for bad in ("nan", "1e3", "inf", "70.25", "-3", "0", "301", "七十"):
            with self.assertRaises(S.SizeChartError):
                S.parse_value(bad, "x")
        self.assertEqual(S.parse_value("７０．５ｃｍ", "x"), 70.5)

    def test_refuse(self):
        for src in ("", "大きさ,着丈\nS,1\n", "サイズ,ウエスト\nS,1\n", "サイズ,着丈,着丈\nS,1,2\n",
                    "サイズ,着丈\n", "サイズ,着丈\nS,1,2\n", "サイズ,着丈\nS,1\nS,2\n",
                    "サイズ,着丈\nS\u202e,1\n", "サイズ,着丈\n" + "".join(f"X{i},1\n" for i in range(21))):
            with self.assertRaises(S.SizeChartError, msg=src):
                S.parse_table(src, "tshirt")
        for sep in ("\t", ";"):
            with self.assertRaisesRegex(S.SizeChartError, "コンマ"):
                S.parse_table(f"サイズ{sep}着丈\nS{sep}1\n", "tshirt")
        with self.assertRaises(S.SizeChartError):
            S.decode("サイズ,着丈\n".encode("cp932"))
        self.assertEqual(S.decode("\ufeffサイズ".encode("utf-8")), "サイズ")
        with self.assertRaises(S.SizeChartError):
            S.pick_size(S.parse_table(CSV, "tshirt"), "XL")

    def test_layout(self):
        cols = S.table_columns([100, 60, 60])
        self.assertEqual(cols[0][1], 148)
        self.assertEqual(cols[0][0] * 2 + sum(w for _, w in cols), S.WIDTH)
        with self.assertRaises(S.SizeChartError):
            S.table_columns([600, 600])
        t = S.parse_table(CSV, "tshirt")
        self.assertEqual(S.canvas_size(t), (1200, 120 + 700 + 40 + 64 * 4 + 110, 860))
        for g in S.GARMENTS.values():
            for d in g.dims:
                self.assertTrue(all(0 <= v <= max(g.box) for v in d.line), d.name)


if __name__ == "__main__":
    unittest.main()
