# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-21・1-22 の共通部品（gpm_core.fill / measure）のテスト（GIMP なしで動く）。"""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import export, fill, measure, report  # noqa: E402


class TestFill(unittest.TestCase):
    def test_kind_and_names(self):
        self.assertEqual(fill.check_kind("solid"), "solid")
        for bad in ("gegl:color", "", None, "SOLID"):
            with self.assertRaises(ValueError):
                fill.check_kind(bad)
        self.assertEqual(fill.solid_name("#3366cc"), "ベタ塗り：#3366CC")
        self.assertEqual(fill.gradient_name("#ff0000", "#0000FF"), "グラデ：#FF0000→#0000FF")
        self.assertEqual(fill.pattern_name("Blue\u202eGrid"), "パターン：BlueGrid")
        with self.assertRaises(Exception):
            fill.solid_name("red")

    def test_pattern_name_must_exist(self):
        have = ["Blue Grid", "Wood"]
        self.assertEqual(fill.check_pattern_name("Wood", have), "Wood")
        for bad in ("/tmp/evil.pat", "", "x" * 61, None, "../Wood"):
            with self.assertRaises(ValueError):
                fill.check_pattern_name(bad, have)

    def test_rect_points(self):
        pts = fill.rect_points(100, 40)
        self.assertEqual(len(pts), 24)
        self.assertEqual(pts[:6], [0.0] * 6)
        self.assertEqual(pts[12:14], [100.0, 40.0])
        for bad in ((0, 10), (10, -1), (True, 10), (10.5, 10), (600000, 10)):
            with self.assertRaises(ValueError):
                fill.rect_points(*bad)


class TestMeasure(unittest.TestCase):
    def test_angle_up_is_plus(self):
        self.assertAlmostEqual(measure.angle_deg(0, 0, 10, 0), 0.0)
        self.assertAlmostEqual(measure.angle_deg(0, 100, 100, 0), 45.0)    # 右上へ（y は下向きに増える）
        self.assertAlmostEqual(measure.angle_deg(0, 0, 100, 100), -45.0)   # 右下へ
        self.assertAlmostEqual(measure.angle_deg(10, 0, 0, 0), 180.0)
        self.assertAlmostEqual(measure.distance(10, 90, 110, 30), 116.619, places=3)

    def test_mm(self):
        self.assertAlmostEqual(measure.px_to_mm(300, 300), 25.4)
        self.assertAlmostEqual(measure.px_to_mm(72, 72), 25.4)
        self.assertAlmostEqual(measure.px_to_mm(300, 72), 105.833, places=3)
        for bad in (0, -1, True, "300", 1e9):
            with self.assertRaises(ValueError):
                measure.px_to_mm(10, bad)

    def test_rows(self):
        cp = [10.0, 90.0] * 3 + [110.0, 30.0] * 3
        self.assertEqual(measure.anchors(cp), [(10.0, 90.0), (110.0, 30.0)])
        row = measure.stroke_row("線", 1, cp, 116.619, 300.0)
        self.assertEqual(len(row), len(measure.HEADER))
        self.assertEqual(row[7], "116.62")
        self.assertEqual(row[9], "30.96")
        self.assertEqual(row[12], "9.87")
        with self.assertRaises(ValueError):
            measure.stroke_row("点", 1, [1.0, 2.0] * 3, 0.0, 300.0)
        with self.assertRaises(ValueError):
            measure.anchors([1.0] * 5)
        sel = measure.selection_row(20, 10, 70, 50, 300.0)
        self.assertEqual(sel[10:12], ["50", "40"])
        self.assertEqual(len(sel), len(measure.HEADER))

    def test_log_name(self):
        self.assertEqual(measure.log_name("チラシ.xcf"), "測定ログ-チラシ.csv")
        self.assertEqual(measure.log_name(""), "測定ログ-画像.csv")

    def test_csv_is_safe_and_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            row = measure.stroke_row('=HYPERLINK("http://example.invalid")', 1,
                                     [0.0, 0.0] * 3 + [3.0, 4.0] * 3, 5.0, 72.0)
            p1 = export.reserve_output(d, measure.log_name("a.xcf"))
            report.write_report(p1, measure.HEADER, [row])
            p2 = export.reserve_output(d, measure.log_name("a.xcf"))
            self.assertNotEqual(p1, p2)
            with open(p1, encoding="utf-8-sig", newline="") as f:
                got = list(csv.reader(f))
            self.assertEqual(got[0][0], "種類")
            self.assertTrue(got[1][1].startswith("'="))


if __name__ == "__main__":
    unittest.main()
