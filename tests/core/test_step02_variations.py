# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-4 の共通部品（gpm_core.variations）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import variations  # noqa: E402


class TestVariations(unittest.TestCase):
    def test_parse_adds_zero_and_sorts(self):
        self.assertEqual(variations.parse_strengths("40, -20 20、-40"), [-40, -20, 0, 20, 40])
        self.assertEqual(variations.parse_strengths("+10 10 −10"), [-10, 0, 10])
        self.assertEqual(variations.parse_strengths("0"), [0])

    def test_parse_rejects(self):
        for text in ("", " ", "150", "-101", "1.5", "20; rm", "a", "1" * 101, None,
                     "-80,-60,-40,-20,10,20,40,60,80"):
            with self.assertRaises(ValueError, msg=repr(text)):
                variations.parse_strengths(text)
        self.assertEqual(len(variations.parse_strengths("-80,-60,-40,-20,20,40,60,80")), 9)

    def test_labels_and_kinds(self):
        self.assertEqual(variations.variant_label("brightness", 20), "明るさ +20")
        self.assertEqual(variations.variant_label("warmth", -40), "温かみ -40")
        self.assertEqual(variations.variant_label("exposure", 0), "元のまま")
        self.assertNotIn("invert", variations.KINDS)
        with self.assertRaises(ValueError):
            variations.variant_label("invert", 10)

    def test_copies_size_and_columns(self):
        variations.check_copies_size(8000, 5000, 5)
        with self.assertRaises(ValueError):
            variations.check_copies_size(8000, 5000, 6)
        self.assertEqual([variations.auto_columns(n) for n in (1, 3, 4, 5, 9)], [1, 3, 2, 3, 3])


if __name__ == "__main__":
    unittest.main()
