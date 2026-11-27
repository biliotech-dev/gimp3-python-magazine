# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-52 引用カード（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import quotecard as Q
from gpm_core import textfit
from gpm_core.text import TextError


def m1(s):
    return len(s)                 # 1 文字＝幅 1


class QuoteCard(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(Q.clean("あい\r\nう\u200bえ\r\r\r\rお\u3000\u3000か"), "あい\nうえ\n\nお か")
        with self.assertRaises(TextError):
            Q.clean("右から\u202e左")
        with self.assertRaises(TextError):
            Q.clean("あ" * 201)
        self.assertEqual(Q.decode("\ufeffあ".encode("utf-8")), "あ")
        for bad in ("あ".encode("shift_jis"), b"a" * 4097):
            with self.assertRaises(Q.QuoteError):
                Q.decode(bad)

    def test_colors(self):
        bg, fg, accent, r = Q.colors("paper")
        self.assertGreaterEqual(r, 4.5)
        for k in ("paper", "night", "mint"):
            self.assertGreaterEqual(Q.colors(k)[3], 4.5)
        with self.assertRaises(Q.QuoteError):
            Q.colors("custom", "#FFF59D", "#FFFFFF")
        self.assertEqual(Q.colors("custom", "#FFFFFF", "#000000")[:2], ("#FFFFFF", "#000000"))

    def test_balance_fixes_short_last_line(self):
        s = "学ぶことをやめた人は、二十歳でも八十歳でも老人です"      # 25 文字
        lines, _ = textfit.wrap(s, 12, m1)
        self.assertTrue(Q.is_short(lines))
        good, w = Q.balance(s, 12, m1)
        self.assertFalse(Q.is_short(good))
        self.assertEqual(len(good), len(lines))
        self.assertEqual(textfit.bad_starts(good), [])
        self.assertLess(w, 12)

    def test_fit(self):
        box = Q.Box(0, 0, 900, 700)
        size, lines, kept = Q.fit("学ぶことをやめた人は、二十歳でも八十歳でも老人です", box, lambda s, z: len(s) * z)
        self.assertFalse(kept)
        z2, l2, k2 = Q.fit("学ぶことをやめた人は、\n二十歳でも八十歳でも老人です", box, lambda s, z: len(s) * z)
        self.assertTrue(k2)
        self.assertEqual(l2, ["学ぶことをやめた人は、", "二十歳でも八十歳でも老人です"])
        self.assertTrue(Q.MIN_SIZE <= size <= Q.MAX_SIZE)
        self.assertLessEqual(len(lines) * size * Q.LINE_GAP, box.h)
        self.assertIsNone(Q.fit("あ" * 200, Q.Box(0, 0, 100, 100), lambda s, z: len(s) * z))

    def test_plan_and_inputs(self):
        with self.assertRaises(Q.QuoteError):
            Q.size_of("a4")
        with self.assertRaises(Q.QuoteError):
            Q.plan(1080, 1080, None, [], 5.0)
        p = Q.plan(1080, 1080, 60, ["あいう", "えお"], 12.0)
        self.assertIn("なし", p[-2])
        self.assertIn("短いまま", p[-1])
        self.assertEqual(Q.check_name("  先生  "), "先生")
        a, b = Q.boxes(1080, 1080)
        self.assertEqual(a.y + a.h, b.y)


if __name__ == "__main__":
    unittest.main()
