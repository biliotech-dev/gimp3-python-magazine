# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import autolayout as A  # noqa: E402


class TestAutoLayout(unittest.TestCase):
    def test_params_and_text(self):
        A.check_params(24, 12, 0, "center")
        for bad in ((-1, 12, 0, "center"), (24, 201, 0, "center"), (24, 12, 4001, "center"), (24, 12, 0, "middle"),
                    (True, 12, 0, "left"), (2.5, 12, 0, "left")):
            with self.assertRaises(A.LayoutError, msg=bad):
                A.check_params(*bad)
        self.assertEqual(A.check_text("ボタン"), "ボタン")
        for bad in ("", "   ", "\u3164", "あ" * 501):
            with self.assertRaises(A.LayoutError):
                A.check_text(bad)

    def test_ink(self):
        w, h = 6, 2
        alpha = bytes([0, 0, 255, 0, 10, 0,
                       0, 1, 0, 0, 0, 0])
        self.assertEqual(A.ink_span(alpha, w, h), (1, 5))
        self.assertIsNone(A.ink_span(bytes(12), w, h))
        with self.assertRaises(A.LayoutError):
            A.ink_span(bytes(5), w, h)

    def test_layout(self):
        band = (100, 50, 100, 40)                       # 真ん中は x=150, y=70
        b, t = A.layout(band, 60, 20, 10, 5, "center")
        self.assertEqual(b, (110, 55, 80, 30))
        self.assertEqual(t, (120, 60))
        b, t = A.layout(band, 60, 20, 10, 5, "left")
        self.assertEqual(b, (100, 55, 80, 30))
        self.assertEqual(t, (110, 60))
        b, t = A.layout(band, 60, 20, 10, 5, "right")
        self.assertEqual(b, (120, 55, 80, 30))
        self.assertEqual(b[0] + b[2], 200)
        self.assertEqual(t, (130, 60))
        b, t = A.layout(band, 20, 20, 10, 5, "center", min_w=120)
        self.assertEqual(b, (90, 55, 120, 30))
        self.assertEqual(t, (140, 60))
        b, t = A.layout(band, 60, 20, 10, 5, "center", height=44)
        self.assertEqual(b, (110, 48, 80, 44))
        self.assertEqual(A.common_height([20, 30, 25], 5), 40)
        with self.assertRaises(A.LayoutError):
            A.common_height([], 5)
        with self.assertRaises(A.LayoutError):
            A.layout(band, 40000, 20, 10, 5, "center")
        self.assertTrue(A.outside((-1, 0, 10, 10), 100, 100))
        self.assertTrue(A.outside((95, 0, 10, 10), 100, 100))
        self.assertFalse(A.outside((0, 0, 100, 100), 100, 100))


if __name__ == "__main__":
    unittest.main()
