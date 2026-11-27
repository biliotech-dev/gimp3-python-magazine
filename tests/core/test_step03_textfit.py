# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import textfit  # noqa: E402


def mono(s):
    return 10 * len(s)


class TestTextfit(unittest.TestCase):
    def test_tokens(self):
        self.assertEqual(textfit.tokens("Hello, big world"), ["Hello", ",", " ", "big", " ", "world"])
        self.assertEqual(textfit.tokens("夏のAI"), ["夏", "の", "AI"])

    def test_wrap_english_by_word(self):
        lines, broke = textfit.wrap("one two three four", 90, mono)
        self.assertEqual(lines, ["one two", "three", "four"])
        self.assertFalse(broke)

    def test_wrap_japanese_kinsoku(self):
        # 幅 5 文字：素直に切ると 2 行目の頭が「。」になる
        lines, _ = textfit.wrap("夏のセール。はじまります", 50, mono, kinsoku=False)
        self.assertEqual(lines, ["夏のセール", "。はじまり", "ます"])
        self.assertEqual(textfit.bad_starts(lines), [2])
        lines, _ = textfit.wrap("夏のセール。はじまります", 50, mono)
        self.assertEqual(lines, ["夏のセー", "ル。はじま", "ります"])
        self.assertEqual(textfit.bad_starts(lines), [])

    def test_hyphens_not_at_start(self):
        # JLReq のハイフン類（cl-03）：‐（U+2010）・–（U+2013）・゠ も行の頭に置かない
        for mark in ("\u2010", "\u2013", "\u30a0"):
            lines, _ = textfit.wrap("あいうえお" + mark + "かきく", 50, mono)
            self.assertEqual(textfit.bad_starts(lines), [], mark)
            self.assertEqual(lines[1][:1], "お")

    def test_wrap_open_bracket_not_at_end(self):
        lines, _ = textfit.wrap("今日は「特売」です", 40, mono)
        self.assertFalse(any(s.endswith("「") for s in lines))

    def test_long_word_is_broken(self):
        lines, broke = textfit.wrap("supercalifragilistic", 50, mono)
        self.assertTrue(broke)
        self.assertTrue(all(mono(s) <= 50 for s in lines))

    def test_hard_newline_kept(self):
        lines, _ = textfit.wrap("A\nB", 100, mono)
        self.assertEqual(lines, ["A", "B"])

    def test_search(self):
        size, tries = textfit.search(lambda s: s <= 37, 8, 200)
        self.assertEqual(size, 37)
        self.assertLessEqual(tries, textfit.max_tries(8, 200))
        self.assertEqual(textfit.search(lambda s: False, 8, 200)[0], None)

    def test_checks(self):
        for bad in ("", "   ", None, "あ" * 1001):
            with self.assertRaises(textfit.FitError):
                textfit.check_text(bad)
        for lo, hi in ((3, 10), (10, 1001), (20, 10), (True, 10)):
            with self.assertRaises(textfit.FitError):
                textfit.check_sizes(lo, hi)
        with self.assertRaises(textfit.FitError):
            textfit.check_box(7, 100)

    def test_describe(self):
        self.assertEqual(textfit.describe(38, ["a", "b"], (300, 120)),
                         "文字の大きさ 38px・2 行で、枠 300×120 に収めました")


if __name__ == "__main__":
    unittest.main()
