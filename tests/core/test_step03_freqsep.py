# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import freqsep as F  # noqa: E402


class TestFreqSep(unittest.TestCase):
    def test_roundtrip_within_one(self):
        rnd = random.Random(1)
        orig = bytes(rnd.randrange(256) if i % 4 != 3 else 255 for i in range(4000))
        low = bytes(rnd.randrange(256) if i % 4 != 3 else 255 for i in range(4000))
        high = F.high_bytes(orig, low)
        self.assertTrue(all(0 <= v <= 255 for v in high))
        self.assertEqual(high[3::4], orig[3::4])
        worst, bad = F.compare(F.join_linear_light(low, high), orig)
        self.assertLessEqual(worst, 1)                       # 最大 1/255（丸め）
        self.assertEqual(bad, 0)
        self.assertEqual(F.high_bytes(b"\xff\x00\x80\xff", b"\x00\xff\x80\xff"), bytes([255 // 2 + 128, (-255) // 2 + 128, 128, 255]))

    def test_checks(self):
        self.assertEqual(F.suggest_radius(3000, 2000), 13)
        self.assertEqual(F.suggest_radius(200, 150), 2)
        self.assertEqual(F.suggest_radius(9000, 6000), 20)
        self.assertEqual(F.check_radius(4, 200, 150), 4.0)
        for r in (0, 65, 40):
            with self.assertRaises(F.FreqSepError):
                F.check_radius(r, 200, 150)
        with self.assertRaises(F.FreqSepError):
            F.check_size(4000, 3001)
        F.check_size(2000, 2000, eight_bit=False)
        with self.assertRaises(F.FreqSepError):
            F.check_size(2000, 2001, eight_bit=False)
        with self.assertRaises(F.FreqSepError):
            F.high_bytes(b"\x00" * 4, b"\x00" * 8)
        self.assertAlmostEqual(F.spread([1, 3]), 1.0)
        self.assertEqual(F.spread([]), 0.0)

    def test_floats_keep_fine_steps_and_bright(self):
        orig = []
        for k in range(200):
            orig += [0.5 + k * 0.00005, 0.5, 0.5, 1.0]
        orig += [1.5, 1.5, 1.5, 1.0]                       # 1.0 を超える明るさ
        low = [0.5 if i % 4 != 3 else 1.0 for i in range(len(orig))]
        high = F.high_floats(orig, low)
        back = F.join_linear_light_floats(low, high)
        worst, bad = F.compare_floats(back, orig)
        self.assertLess(worst, 0.001)
        self.assertEqual(bad, 0)
        self.assertEqual(len({round(back[i], 6) for i in range(0, 800, 4)}), 200)
        self.assertAlmostEqual(back[800], 1.5, places=5)
        eight = F.compare_floats([v / 255 for v in F.high_bytes(bytes([200, 0, 0, 255]), bytes([0, 0, 0, 255]))],
                                 [0.5, 0.5, 0.5, 1.0])
        self.assertGreater(eight[0], 1)                     # 8 ビットの値を小数とくらべれば、ちがいが出る
        self.assertTrue(F.is_eight_bit("u8-non-linear") and not F.is_eight_bit("u16-linear"))
        self.assertEqual(F.precision_label("float-linear"), "32 ビット浮動小数点（リニア）")
        self.assertEqual(F.precision_label("u16-non-linear"), "16 ビット整数（ガンマ）")


if __name__ == "__main__":
    unittest.main()
