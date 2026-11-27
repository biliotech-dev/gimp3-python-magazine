# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-18 ダブルトーン（core.duotone）の単体テスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import duotone as D


class Tables(unittest.TestCase):
    def test_white_stays_white_and_order_kept(self):
        r, g, b = D.tables("#1f4e8c")
        self.assertEqual((r[255], g[255], b[255]), (255, 255, 255))   # 紙の白は白のまま
        self.assertLess(max(r[0], g[0], b[0]), 40)                    # 黒は暗く
        lum = [D._luma((r[i], g[i], b[i])) for i in range(256)]
        self.assertTrue(all(lum[i] <= lum[i + 1] for i in range(255)))  # 明るさの順番は変わらない
        self.assertGreater(b[128], r[128])                            # 中間は青みがかる

    def test_strength_zero_is_black_only(self):
        r, g, b = D.tables("#c0392b", 0)
        self.assertEqual(r[255], 255)
        self.assertLessEqual(abs(r[128] - g[128]), 3)                 # 墨だけなら、ほぼ灰色

    def test_apply_keeps_alpha(self):
        tabs = D.tables("#9c6b30")
        out = D.apply(bytes([255, 255, 0, 128, 128, 0]), tabs)
        self.assertEqual(out[0:4], bytes([255, 255, 255, 255]))
        self.assertEqual(out[7], 128)
        self.assertEqual(out[11], 0)
        with self.assertRaises(D.DuotoneError):
            D.apply(b"\x00\x01\x02", tabs)


class Checks(unittest.TestCase):
    def test_colors(self):
        self.assertEqual(D.check_color(" #2A7F3C "), "#2a7f3c")
        for bad in ["red", "#12345", "#1234567", "#12345g", "#2a7f3c; rm -rf /", "#ffffff", "\u202e#2a7f3c"]:
            with self.assertRaises(D.DuotoneError, msg=bad):
                D.check_color(bad)
        self.assertEqual(D.pick("custom", "#2a7f3c"), ("墨＋#2a7f3c", "#2a7f3c"))
        self.assertEqual(D.pick("blue", "x")[0], "墨＋青")
        with self.assertRaises(D.DuotoneError):
            D.pick("green", "")

    def test_limits(self):
        with self.assertRaises(D.DuotoneError):
            D.check_strength(101)
        with self.assertRaisesRegex(D.DuotoneError, "4,000 万"):
            D.check_pixels(8000, 6000)


if __name__ == "__main__":
    unittest.main()
