# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-19・1-20 の共通部品（gpm_core.adjust）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import adjust  # noqa: E402


class TestPresets(unittest.TestCase):
    def test_params(self):
        self.assertEqual(adjust.preset_params("brightness", 20), ("gegl:brightness-contrast", [("brightness", 0.1)]))
        self.assertEqual(adjust.preset_params("contrast", -100), ("gegl:brightness-contrast", [("contrast", 0.0)]))
        self.assertEqual(adjust.preset_params("saturation", -100), ("gegl:saturation", [("scale", 0.0)]))
        self.assertEqual(adjust.preset_params("warmth", 50), ("gegl:color-temperature", [("intended-temperature", 7500.0)]))
        self.assertEqual(adjust.preset_params("exposure", 50), ("gegl:exposure", [("exposure", 1.0)]))
        self.assertEqual(adjust.preset_params("invert", 0), ("gegl:invert-gamma", []))

    def test_rejects(self):
        for kind, s in (("gegl:rm", 0), ("", 0), ("brightness", 101), ("brightness", -101),
                        ("brightness", 1.5), ("brightness", True), ("brightness", "10")):
            with self.assertRaises(ValueError, msg=(kind, s)):
                adjust.preset_params(kind, s)

    def test_names(self):
        self.assertEqual(adjust.adjust_name("brightness", 20), "調整：明るさ +20")
        self.assertEqual(adjust.adjust_name("warmth", -30), "調整：温かみ -30")
        self.assertEqual(adjust.adjust_name("invert", 55), "調整：色の反転")
        self.assertEqual(adjust.clip_group_name("ロゴ\u202e"), "クリップ：ロゴ")
        self.assertTrue(adjust.scope_group_name("あ" * 50).startswith("調整の範囲："))
        self.assertLessEqual(len(adjust.scope_group_name("あ" * 50)), len("調整の範囲：") + 30)


if __name__ == "__main__":
    unittest.main()
