# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-23（チラシの価格表示）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import price as P  # noqa: E402
from gpm_core.price import PriceError  # noqa: E402


class Tax(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(P.with_tax(1800, 10), 1980)
        self.assertEqual(P.with_tax(10000, 10), 11000)
        self.assertEqual(P.with_tax(150, 8), 162)        
        self.assertEqual(P.with_tax(0, 10), 0)

    def test_rounding(self):
        self.assertEqual(P.round_yen(Fraction(33, 2), "floor"), 16)
        self.assertEqual(P.round_yen(Fraction(33, 2), "round"), 17)     # 0.5 は切り上げ
        self.assertEqual(P.round_yen(Fraction(35, 2), "round"), 18)
        self.assertEqual(P.round_yen(Fraction(33, 2), "ceil"), 17)
        self.assertEqual(P.round_yen(Fraction(110), "ceil"), 110)
        with self.assertRaises(PriceError):
            P.round_yen(Fraction(1), "bank")

    def test_float_bug(self):
        self.assertEqual(P.with_tax_naive(100, 10, "ceil"), 111)
        self.assertEqual(P.with_tax(100, 10, "ceil"), 110)
        self.assertEqual(P.with_tax_naive(15, 10, "round"), 16)
        self.assertEqual(P.with_tax(15, 10, "round"), 17)
        self.assertEqual(P.with_tax(225, 8, "ceil"), 243)

    def test_no_float_error_wide(self):
        for base in range(0, 5000):
            for rate in (8, 10):
                self.assertEqual(P.with_tax(base, rate, "ceil"), -(-base * (100 + rate) // 100))

    def test_from_total(self):
        p = P.make_price(1000, 10, "total")
        self.assertEqual((p.total, p.base, p.tax, p.exact), (1000, 909, 91, False))
        p = P.make_price(11000, 10, "total")
        self.assertEqual((p.base, p.tax, p.exact), (10000, 1000, True))
        self.assertTrue(any("999円" in t for t in P.notes(P.make_price(1000, 10, "total"), "nuki", "floor", 0.35)))
        self.assertEqual(P.notes(P.make_price(1000, 10, "total"), "komi", "floor", 0.35), [])

    def test_refuse(self):
        for args in ((-1, 10), (P.MAX_PRICE + 1, 10), (100, 31), (1.5, 10), (True, 10)):
            with self.assertRaises(PriceError):
                P.make_price(*args)
        with self.assertRaises(PriceError):
            P.make_price(100, 10, "net")


class Text(unittest.TestCase):
    def test_styles(self):
        p = P.make_price(10000, 10)
        self.assertEqual(P.plain(p, "komi"), "11,000円（税込）")
        self.assertEqual(P.plain(p, "nuki"), "11,000円（税抜価格10,000円）")
        self.assertEqual(P.plain(p, "uchi"), "11,000円（うち消費税額等1,000円）")
        self.assertEqual(P.plain(p, "nuki-main"), "10,000円（税込価格11,000円）")
        self.assertEqual(P.plain(p, "komi", "特価"), "特価 11,000円（税込）")
        with self.assertRaises(PriceError):
            P.plain(p, "other")

    def test_markup_sizes(self):
        mk = P.markup(P.make_price(1800, 10), size_px=120, dpi=300)
        self.assertIn('<span size="29491">1,980</span>', mk)       # 120px は 300dpi で 28.8pt
        self.assertIn('<span size="14746">円</span>', mk)
        self.assertTrue(mk.startswith("<markup>") and mk.endswith("</markup>"))

    def test_markup_escape(self):
        mk = P.markup(P.make_price(1800, 10), label='A&B <b>"x"')
        self.assertIn("A&amp;B &lt;b&gt;&quot;x&quot;", mk)
        self.assertNotIn("<b>", mk)

    def test_checks(self):
        for kw in ({"label": "x" * 21}, {"label": "a\nb"}, {"yen_ratio": 0.1}, {"note_ratio": 1.5},
                   {"size_px": 2}, {"dpi": 0}):
            with self.assertRaises(PriceError):
                P.markup(P.make_price(1800, 10), **kw)

    def test_nuki_main_note(self):
        n = P.notes(P.make_price(10000, 10), "nuki-main", "floor", 0.35)
        self.assertTrue(any("ことさら強調" in t for t in n) and any("0.5 倍以上" in t for t in n))
        n = P.notes(P.make_price(10000, 10), "nuki-main", "floor", 0.6)
        self.assertFalse(any("0.5 倍以上" in t for t in n))

    def test_color(self):
        self.assertTrue(P.re_color("#D32F2F"))
        for s in ("red", "#12345", "#GGGGGG", "#1234567"):
            self.assertFalse(P.re_color(s))

    def test_disclaimer(self):
        self.assertIn("最新の案内で確かめて", P.DISCLAIMER)


if __name__ == "__main__":
    unittest.main()
