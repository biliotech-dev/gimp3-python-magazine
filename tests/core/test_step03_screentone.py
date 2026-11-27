# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-43 スクリーントーン（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import screentone as S  # noqa: E402


class TestTone(unittest.TestCase):
    def test_period(self):
        self.assertEqual(S.period(600, 60), 10.0)
        self.assertEqual(S.period(350, 60), 5.833)
        for dpi, lpi in ((72, 60), (150, 60)):                  # 1.2px・2.5px は点にならない
            with self.assertRaises(S.ToneError) as cm:
                S.period(dpi, lpi)
            self.assertIn("細かすぎます", str(cm.exception))
        with self.assertRaises(S.ToneError):
            S.period(6000, 20)                                   # 300px
        for bad in (19, 151, 60.5, True, "60"):
            with self.assertRaises(S.ToneError):
                S.check_lpi(bad)

    def test_settings(self):
        s = S.settings(600, 60, 45, "circle")
        self.assertEqual(s, {"color-model": "black-on-white", "pattern": "circle", "period": 10.0, "angle": 45.0, "aa-samples": 1})
        for bad in (91, -90.5, float("nan"), True):
            with self.assertRaises(S.ToneError):
                S.check_angle(bad)
        with self.assertRaises(S.ToneError):
            S.check_shape("star")

    def test_helpers(self):
        self.assertEqual(S.gray_hex(50), "#808080")
        self.assertEqual(S.gray_hex(0), "#ffffff")
        self.assertEqual(S.black_ratio(bytes([0, 255, 127, 128])), 0.5)
        self.assertEqual(S.table([(10, 0.021), (50, 0.344)]), "灰色 10% → 黒 2%・灰色 50% → 黒 34%")
        self.assertEqual(len(S.notes(72, 60)), 2)
        self.assertEqual(len(S.notes(600, 60)), 1)                 # 拡大・縮小の注意だけ
        self.assertIn("1200dpi", S.notes(300, 60)[0])
        self.assertEqual(S.check_square(600, 600.0), 600.0)
        with self.assertRaises(S.ToneError):
            S.check_square(600, 300)
        self.assertEqual(S.gray_count(bytes([0, 255, 1, 254])), 2)
        self.assertEqual(S.layer_name(60, 45.0, "circle"), "トーン（60 線・45 度・丸）")


if __name__ == "__main__":
    unittest.main()
