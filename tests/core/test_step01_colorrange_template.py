# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-23・1-24 の共通部品（gpm_core.colorrange / template）のテスト（GIMP なしで動く）。"""
import colorsys
import struct
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import colorrange as cr, template  # noqa: E402


def hsv(hexcolor):
    r, g, b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hsv(r, g, b)


class TestColorRange(unittest.TestCase):
    def test_presets(self):
        self.assertEqual(cr.kind("sample-fg"), "sample")
        self.assertEqual(cr.kind("sample-sel"), "sample")
        for bad in ("gegl:threshold", "", None, "skin", "Sample-fg"):     # 決まった肌の範囲のプリセットはない
            with self.assertRaises(ValueError):
                cr.check_preset(bad)

    def test_hue_wraps_at_zero(self):
        self.assertTrue(cr.hue_in(350, 330, 30))
        self.assertTrue(cr.hue_in(10, 330, 30))
        self.assertFalse(cr.hue_in(40, 330, 30))
        self.assertTrue(cr.hue_in(360, 330, 30))
        self.assertFalse(cr.hue_in(30, 330, 30))           # 30 は「黄系」の側

    def test_hue_presets(self):
        self.assertTrue(cr.match_hsv(*hsv("#FF002A"), "reds"))    # 色相 約350度
        self.assertTrue(cr.match_hsv(*hsv("#0000FF"), "blues"))
        self.assertFalse(cr.match_hsv(*hsv("#808080"), "reds"))   # 灰色は色合いに入れない
        self.assertFalse(cr.match_hsv(*hsv("#100000"), "reds"))   # ほとんど黒も入れない

    def test_sample_follows_the_picked_color(self):
        w = cr.check_widths(10, 0.15, 0.25)
        def near(sample_hex, hexcolor):
            smp = cr.sample_from_rgb(*(int(sample_hex[i:i + 2], 16) for i in (1, 3, 5)))
            return cr.match_hsv(*hsv(hexcolor), "sample-fg", smp, w)
        # どの見本から始めても、その色と近い色を選ぶ。どれかが「標準」ではない
        self.assertEqual([near("#E0AC69", c) for c in ("#E0AC69", "#C68642", "#8D5524")], [True, True, False])
        self.assertEqual([near("#8D5524", c) for c in ("#E0AC69", "#C68642", "#8D5524")], [False, True, True])
        self.assertEqual([near("#C68642", c) for c in ("#E0AC69", "#C68642", "#8D5524")], [True, True, True])
        self.assertFalse(near("#E0AC69", "#0000FF"))
        self.assertTrue(near("#FF0000", "#FF002A"))                  # 0 度をまたいでも近い（約 10 度）
        self.assertTrue(near("#808080", "#7A7F80"))                  # 灰色の見本では色相を見ない
        with self.assertRaises(ValueError):
            cr.match_hsv(*hsv("#E0AC69"), "sample-fg")              # 見本なしでは選ばない

    def test_sample_helpers(self):
        self.assertEqual(cr.hue_distance(350, 10), 20)
        self.assertEqual(cr.hue_distance(10, 190), 180)
        for bad in ((0, 0.15, 0.25), (10, 0, 0.25), (10, 0.15, 2), ("10", 0.15, 0.25)):
            with self.assertRaises(ValueError):
                cr.check_widths(*bad)
        with self.assertRaises(ValueError):
            cr.sample_from_rgb(256, 0, 0)
        rgba = bytes([200, 100, 50, 255, 100, 50, 0, 255, 0, 0, 255, 0])   # 3つ目は透明
        self.assertEqual(cr.mean_rgb(rgba, bytes([255, 255, 255])), (150, 75, 25))
        self.assertEqual(cr.mean_rgb(rgba, bytes([255, 0, 255])), (200, 100, 50))
        self.assertIsNone(cr.mean_rgb(rgba, bytes([0, 0, 255])))
        self.assertEqual(cr.hex_text((141, 85, 36)), "#8D5524")

    def test_luma_table(self):
        t = cr.luma_table("highlights")
        self.assertEqual((t[191], t[192], t[255]), (0, 255, 255))
        with self.assertRaises(ValueError):
            cr.luma_table("reds")

    def test_masks(self):
        raw = bytes([200, 255, 70, 255, 250, 10, 100, 255])        # Y'A：明るい・青相当・透明な白・中間
        self.assertEqual(cr.mask_from_luma_alpha(raw, "highlights"), bytes([255, 0, 0, 0]))
        hv = struct.pack("8f", *hsv("#FF0000"), 1.0, *hsv("#FF0000"), 0.2)
        self.assertEqual(cr.mask_from_hsva(hv, "reds"), bytes([255, 0]))   # 透明に近い赤は選ばない
        with self.assertRaises(ValueError):
            cr.check_pixels(5000, 5000)
        self.assertEqual(cr.ratio_text(1, 4), "25.0%")


class TestTemplate(unittest.TestCase):
    def test_flyer_b5_is_jis(self):
        p = template.flyer_plan("flyer-b5", False, 300, 3.0, 5.0)
        self.assertEqual((p.trim.w, p.trim.h), (2150, 3035))        # 182×257mm（JIS B5）
        self.assertEqual((p.width, p.height), (2220, 3105))         # まわり 3mm（35px）
        self.assertEqual((p.safe.x, p.safe.w), (94, 2032))
        xs, ys = template.guide_positions(p)
        self.assertEqual(xs, [35, 94, 1110, 2126, 2185])
        self.assertEqual(ys, [35, 94, 1552, 3011, 3070])

    def test_flyer_checks(self):
        for args in (("flyer-b6", False, 300, 3.0, 5.0), ("flyer-a4", False, 72, 3.0, 5.0),
                     ("flyer-a4", False, 300, 9.0, 5.0), ("flyer-a4", False, 300, 3.0, 40.0)):
            with self.assertRaises(ValueError):
                template.flyer_plan(*args)
        p = template.flyer_plan("flyer-a4", True, 300, 0.0, 0.0)
        self.assertEqual((p.width, p.height), (3508, 2480))

    def test_sns(self):
        p = template.sns_plan("sns-youtube-banner")
        self.assertEqual((p.width, p.height), (2048, 1152))
        self.assertEqual((p.safe.w, p.safe.h), (1235, 338))
        p = template.sns_plan("sns-note-site-header")
        self.assertEqual((p.safe.x, p.safe.w), (320, 1280))
        xs, ys = template.guide_positions(p)
        self.assertEqual((xs, ys), ([320, 960, 1600], [320]))
        with self.assertRaises(ValueError):
            template.sns_plan("sns-tiktok")
        self.assertIn("sns-instagram-stories-ad", template.preset_ids())


if __name__ == "__main__":
    unittest.main()
