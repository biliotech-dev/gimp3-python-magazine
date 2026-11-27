# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-16（比較明合成）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import lighten  # noqa: E402
from gpm_core.lighten import Shot  # noqa: E402


class TestLighten(unittest.TestCase):
    def test_pick(self):
        keep, skipped = lighten.pick([Path("a.JPG"), Path("b.png"), Path("c.tiff"), Path("d.webp"), Path("e.gif")])
        self.assertEqual([p.name for p in keep], ["a.JPG", "b.png", "c.tiff"])
        self.assertEqual([n for n, _ in skipped], ["d.webp", "e.gif"])

    def test_size_reason(self):
        self.assertIsNone(lighten.size_reason((6000, 4000), (6000, 4000)))
        self.assertIn("入れ替わって", lighten.size_reason((6000, 4000), (4000, 6000)))
        self.assertIn("大きさが違います", lighten.size_reason((6000, 4000), (5999, 4000)))

    def test_luma(self):
        self.assertEqual(lighten.luma_points(0, 0, 0), 0.0)
        self.assertAlmostEqual(lighten.luma_points(255, 255, 255), 100.0)
        self.assertAlmostEqual(lighten.luma_points(8, 10, 24), (0.299 * 8 + 0.587 * 10 + 0.114 * 24) / 2.55)

    def test_outliers(self):
        shots = [Shot(f"f{i}", 10, 10, 3.3) for i in range(9)] + [Shot("car", 10, 10, 20.3)]
        self.assertEqual([s.name for s in lighten.bright_outliers(shots, 10)], ["car"])
        self.assertEqual(lighten.bright_outliers(shots, 0), [])
        self.assertEqual(lighten.bright_outliers(shots, 17), [s for s in shots if s.name == "car"])
        self.assertEqual(lighten.bright_outliers(shots, 18), [])
        self.assertEqual(lighten.bright_outliers(shots[:2], 1), [])         # 2 枚では真ん中の値が決まらない
        note = lighten.bright_note(shots, lighten.bright_outliers(shots, 10), False)
        self.assertIn("car（20.3）", note[0])
        self.assertIn("真ん中の値は 3.3", note[0])

    def test_check_step(self):
        self.assertEqual(lighten.check_step(0), 0)
        for bad in (-1, 101, True, 1.5):
            with self.assertRaises(lighten.LightenError):
                lighten.check_step(bad)

    def test_bytes(self):
        self.assertEqual(lighten.layers_bytes(120, 6000, 4000), 120 * 6000 * 4000 * 3)
        self.assertEqual(lighten.human_bytes(lighten.layers_bytes(120, 6000, 4000)), "8.0GB")
        self.assertEqual(lighten.human_bytes(lighten.layers_bytes(10, 320, 240)), "2.2MB")

    def test_names(self):
        self.assertEqual(lighten.result_name(9), "比較明合成（9 枚）")
        self.assertEqual(lighten.describe(9, 3, (320, 240)), "9 枚を重ねる（320x240）・飛ばした 3")


if __name__ == "__main__":
    unittest.main()
