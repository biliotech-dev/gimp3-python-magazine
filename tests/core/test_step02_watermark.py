# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-5 の共通部品（gpm_core.watermark）のテスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import watermark  # noqa: E402


class TestPreset(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "logo.png").write_bytes(b"x")
        (self.base / "sub").mkdir()
        (self.base / "sub" / "a.png").write_bytes(b"x")
        os.symlink(self.base / "logo.png", self.base / "link.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults(self):
        p = watermark.load_preset_text('{"text":"© biliotech","position":"bottom-right"}')
        self.assertEqual((p.size, p.opacity, p.margin, p.gap, p.color, p.fmt, p.quality, p.suffix),
                         (5, 50, 3, 100, "#FFFFFF", "jpeg", 90, "-wm"))
        self.assertIsNone(p.logo)

    def test_logo_must_be_beside_preset(self):
        p = watermark.load_preset_text('{"logo":"logo.png","position":"top"}', self.base)
        self.assertEqual(p.logo, self.base / "logo.png")
        for name in ("../logo.png", "/etc/passwd", "sub/a.png", "sub\\\\a.png", "link.png", ".logo.png",
                     "logo.gif", "none.png", ""):
            with self.assertRaises(watermark.RecipeError, msg=name):
                watermark.load_preset_text('{"logo":"%s","position":"top"}' % name, self.base)
        with self.assertRaises(watermark.RecipeError):
            watermark.load_preset_text('{"logo":"logo.png","position":"top"}')      # ファイルから読まないとき

    def test_rejects(self):
        bad = ['{"text":"a"}', '{"text":"a","position":"middle"}', '{"position":"top"}',
               '{"text":"   ","position":"top"}', '{"text":"a\\u202eb","position":"top"}',
               '{"text":"a","position":"top","size":0}', '{"text":"a","position":"top","opacity":101}',
               '{"text":"a","position":"top","color":"white"}', '{"text":"a","position":"top","opacty":5}',
               '{"text":"a","position":"top","output":{"format":"gif"}}',
               '{"text":"a","position":"top","output":{"format":"png","suffix":"/x"}}',
               '{"text":"a","position":"top","position":"left"}', '{"text":"' + "a" * 61 + '","position":"top"}']
        for t in bad:
            with self.assertRaises(watermark.RecipeError, msg=t):
                watermark.load_preset_text(t)


class TestPlace(unittest.TestCase):
    def test_anchor(self):
        a = watermark.anchor_xy
        self.assertEqual(a(1200, 800, 200, 40, "bottom-right", 24), (976, 736))
        self.assertEqual(a(1200, 800, 200, 40, "top-left", 24), (24, 24))
        self.assertEqual(a(1200, 800, 200, 40, "center", 24), (500, 380))
        with self.assertRaises(ValueError):
            a(1200, 800, 200, 40, "tile", 24)

    def test_tile_covers_and_limits(self):
        pos = watermark.tile_xy(1200, 800, 200, 40, 100)
        self.assertTrue(any(x <= 0 for x, _ in pos) and any(x + 200 >= 1200 for x, _ in pos))
        self.assertTrue(all(y < 800 for _, y in pos))
        self.assertNotEqual(pos[0][0], [p for p in pos if p[1] == 80][0][0])     # 1 段ごとにずらす
        with self.assertRaises(ValueError):
            watermark.tile_xy(4000, 3000, 10, 5, 10)

    def test_clip_and_pct(self):
        self.assertEqual(watermark.clip_rect(-10, 5, 50, 50, 30, 30), (10, 0, 0, 5, 30, 25))
        self.assertIsNone(watermark.clip_rect(40, 0, 10, 10, 30, 30))
        self.assertEqual(watermark.pct_px(800, 4), 32)
        self.assertEqual(watermark.pct_px(10, 1), 1)



class TestLogoSkip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = Path(self.tmp.name)
        (self.src / "logo.png").write_bytes(b"LOGO-BYTES")
        (self.src / "copy.png").write_bytes(b"LOGO-BYTES")      # 中身が同じ
        (self.src / "same-size.png").write_bytes(b"LOGO-BYTEZ")  # 大きさだけ同じ
        (self.src / "photo.jpg").write_bytes(b"photo")
        self.files = [Path("copy.png"), Path("logo.png"), Path("photo.jpg"), Path("same-size.png")]

    def tearDown(self):
        self.tmp.cleanup()

    def test_logo_inside_input(self):
        keep, skipped = watermark.split_logo_files(self.src, self.files, self.src / "logo.png")
        self.assertEqual(keep, [Path("photo.jpg"), Path("same-size.png")])
        self.assertEqual(skipped, [("copy.png", watermark.LOGO_SKIP_SAME), ("logo.png", watermark.LOGO_SKIP_SELF)])

    def test_logo_outside_input_copy_is_skipped(self):
        other = tempfile.TemporaryDirectory()
        try:
            logo = Path(other.name) / "logo.png"
            logo.write_bytes(b"LOGO-BYTES")
            keep, skipped = watermark.split_logo_files(self.src, self.files, logo)
            self.assertEqual(keep, [Path("photo.jpg"), Path("same-size.png")])
            self.assertEqual([r for r, _ in skipped], ["copy.png", "logo.png"])
            self.assertTrue(all(why == watermark.LOGO_SKIP_SAME for _, why in skipped))
        finally:
            other.cleanup()

    def test_no_logo(self):
        keep, skipped = watermark.split_logo_files(self.src, self.files, None)
        self.assertEqual((keep, skipped), (self.files, []))


if __name__ == "__main__":
    unittest.main()
