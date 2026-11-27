# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-17（ファビコン一式）の計算のテスト。GIMP なしで動く。"""
import json
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import favicon  # noqa: E402
from gpm_core.favicon import FaviconError  # noqa: E402


def solid(size, rgba):
    return bytes(rgba) * (size * size)


class TestFavicon(unittest.TestCase):
    def test_square_plan(self):
        sq = favicon.square_plan(1600, 900)
        self.assertEqual((sq.side, sq.x, sq.y, sq.cut_x, sq.cut_y), (900, 350, 0, 350, 0))
        sq = favicon.square_plan(1600, 900, "pad")
        self.assertEqual((sq.side, sq.x, sq.y, sq.cut_x), (1600, 0, 350, 0))
        sq = favicon.square_plan(901, 900)              # 割り切れない 1px は右（下）が切れる
        self.assertEqual((sq.x, sq.cut_x), (0, 0))
        with self.assertRaises(FaviconError):
            favicon.square_plan(63, 500)
        with self.assertRaises(FaviconError):
            favicon.square_plan(500, 500, "stretch")

    def test_checks(self):
        self.assertEqual(favicon.check_ico("16-32"), (16, 32))
        with self.assertRaises(FaviconError):
            favicon.check_ico("64")
        self.assertEqual(favicon.check_color(" #ff8800 ", "色"), "#FF8800")
        for bad in ("white", "#FFF", "#GGGGGG", ""):
            with self.assertRaises(FaviconError):
                favicon.check_color(bad, "色")
        self.assertEqual(favicon.check_text("  サイト  ", "名前", 45), "サイト")
        for bad in ("", "a\nb", "a\u202eb", "x" * 46):
            with self.assertRaises(FaviconError):
                favicon.check_text(bad, "名前", 45)

    def test_prefix(self):
        for s, want in (("/", "/"), ("", ""), ("./", "./"), ("/assets", "/assets/"), ("img/", "img/"),
                        ("/a_b-c.d~e/", "/a_b-c.d~e/")):
            self.assertEqual(favicon.check_prefix(s), want)
        for bad in ("//evil.example/", "https://x.example/", "javascript:alert(1)", "/a/../b/", "/a b/",
                    '/"onload="x/', "/<x>/", "\\\\server/"):
            with self.assertRaises(FaviconError):
                favicon.check_prefix(bad)

    def test_safe_px(self):
        self.assertEqual(favicon.safe_px(512, "circle"), 409)
        self.assertEqual(favicon.safe_px(512, "square"), 289)
        half_diag = 289 / 2 * 2 ** 0.5                  # 四角の角が、半径 40%（204.8px）の円に入る
        self.assertLess(half_diag, 0.4 * 512)
        with self.assertRaises(FaviconError):
            favicon.safe_px(512, "big")

    def test_outside_safe(self):
        self.assertEqual(favicon.outside_safe(solid(20, (255, 255, 255, 255)), 20, (255, 255, 255)), 0)
        # 全部オレンジなら、円の外の画素がすべて数えられる（20x20 で円の内側は 200 個前後）
        n = favicon.outside_safe(solid(20, (240, 140, 0, 255)), 20, (255, 255, 255))
        inside = sum(1 for y in range(20) for x in range(20) if (x + 0.5 - 10) ** 2 + (y + 0.5 - 10) ** 2 <= 64)
        self.assertEqual(n, 400 - inside)
        with self.assertRaises(FaviconError):
            favicon.outside_safe(b"\0" * 10, 20, (0, 0, 0))

    def test_tab_contrast(self):
        self.assertEqual(favicon.tab_contrast(solid(16, (0, 0, 0, 0))), [("明るいタブ", 0), ("暗いタブ", 0)])
        self.assertEqual(favicon.tab_contrast(solid(16, (0, 0, 0, 255))), [("明るいタブ", 255), ("暗いタブ", 32)])
        notes = favicon.faint_notes([("明るいタブ", 255), ("暗いタブ", 32)])
        self.assertEqual(len(notes), 1)
        self.assertIn("暗いタブ（差 32）", notes[0])
        self.assertNotIn("明るいタブ", notes[0])
        self.assertEqual(favicon.faint_notes([("明るいタブ", 64), ("暗いタブ", 64)]), [])

    def test_notes(self):
        sq = favicon.square_plan(1600, 900)
        n = favicon.notes(sq, 1600, 900, 0, "circle")
        self.assertEqual(len(n), 1)
        self.assertIn("左右を 350px ずつ切りました（44%）", n[0])
        n = favicon.notes(favicon.square_plan(200, 200), 200, 200, 5, "circle")
        self.assertEqual(len(n), 2)
        self.assertIn("引き延ばし", n[0])
        self.assertIn("square", n[1])
        self.assertEqual(favicon.notes(favicon.square_plan(1024, 1024), 1024, 1024, 0, "circle"), [])

    def test_manifest_and_tags(self):
        m = json.loads(favicon.manifest('A&B "<x>"', "AB", "#112233", "#FFFFFF", "/assets/"))
        self.assertEqual(m["name"], 'A&B "<x>"')
        self.assertEqual([i["src"] for i in m["icons"]],
                         ["/assets/icon-192.png", "/assets/icon-512.png", "/assets/icon-maskable-512.png"])
        self.assertEqual(m["icons"][2]["purpose"], "maskable")
        self.assertNotIn("purpose", m["icons"][1])         # 1 つのアイコンに any と maskable を兼ねさせない
        m = json.loads(favicon.manifest("S", "S", "#000000", "#FFFFFF", "/", maskable=False))
        self.assertEqual(len(m["icons"]), 2)
        t = favicon.tags("/", "#112233", (16, 32))
        self.assertIn('<link rel="icon" href="/favicon.ico" sizes="16x16 32x32">', t)
        self.assertIn('<meta name="theme-color" content="#112233">', t)
        self.assertEqual(len(t.splitlines()), 4)

    def test_names(self):
        self.assertEqual(favicon.file_names(), ["favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png",
                                                "icon-maskable-512.png", "manifest.webmanifest", "favicon-tags.html"])
        self.assertNotIn("icon-maskable-512.png", favicon.file_names(False))
        c = favicon.folder_candidates(3)
        self.assertEqual(c, ["favicon", "favicon (2)", "favicon (3)"])

    def test_ico_sizes(self):
        head = struct.pack("<HHH", 0, 1, 2)
        e = lambda w: bytes([w, w, 0, 0]) + b"\0" * 12
        self.assertEqual(favicon.ico_sizes(head + e(32) + e(0)), [(32, 32), (256, 256)])
        for bad in (b"", struct.pack("<HHH", 0, 2, 1) + e(16), struct.pack("<HHH", 0, 1, 3) + e(16),
                    b"\x89PNG\r\n\x1a\n" + b"\0" * 30):
            with self.assertRaises(FaviconError):
                favicon.ico_sizes(bad)

    def test_describe(self):
        d = favicon.describe(favicon.square_plan(1024, 1024), (16, 32), "square")
        self.assertIn("favicon.ico（16・32px）", d)
        self.assertIn("289px", d)
        self.assertNotIn("マスカブル", favicon.describe(favicon.square_plan(1024, 1024), (32,), None))


if __name__ == "__main__":
    unittest.main()
