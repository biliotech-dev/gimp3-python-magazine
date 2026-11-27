# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-55 LINE スタンプの規格での書き出し（GIMP なし）。"""
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import linestamp as L


def rgba(w, h, box=None, a=255):
    px = bytearray(w * h * 4)
    if box:
        x0, y0, bw, bh = box
        for y in range(y0, y0 + bh):
            for x in range(x0, x0 + bw):
                px[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes((10, 20, 30, a))
    return bytes(px)


class LineStamp(unittest.TestCase):
    def test_bbox(self):
        self.assertEqual(L.alpha_bbox(rgba(20, 10, (3, 2, 5, 4)), 20, 10), (3, 2, 5, 4))
        self.assertIsNone(L.alpha_bbox(rgba(5, 5), 5, 5))
        self.assertAlmostEqual(L.opaque_share(rgba(10, 10, (0, 0, 5, 10))), 0.5)
        with self.assertRaises(L.StampError):
            L.alpha_bbox(b"\0" * 7, 1, 2)
        self.assertTrue(L.has_background(rgba(6, 4, (0, 0, 6, 4)), 6, 4))
        self.assertFalse(L.has_background(rgba(6, 4, (1, 0, 5, 4)), 6, 4))

    def test_fit_sticker(self):
        f = L.fit(800, 521, L.STICKER_MAX, 10, False)
        self.assertEqual((f.W % 2, f.H % 2), (0, 0))
        self.assertLessEqual(f.W, 370)
        self.assertLessEqual(f.H, 320)
        self.assertGreaterEqual(min(f.ox, f.oy), 10)
        self.assertEqual(L.naive_fit(800, 521, L.STICKER_MAX), (370, 241))       # 奇数・余白なし
        small = L.fit(101, 51, L.STICKER_MAX, 10, False)
        self.assertEqual((small.sw, small.sh, small.W, small.H, small.scale), (101, 51, 122, 72, 1.0))  # 大きくしない

    def test_fit_fixed(self):
        m = L.fit(800, 521, L.MAIN, 10, True)
        self.assertEqual((m.W, m.H, m.sw), (240, 240, 220))
        t = L.fit(800, 521, L.TAB, L.TAB_MARGIN, True)
        self.assertEqual((t.W, t.H), (96, 74))
        self.assertLessEqual(t.sh, 74 - 8)
        with self.assertRaises(L.StampError):
            L.fit(10, 10, L.TAB, 40, True)

    def test_count_pick(self):
        L.check_count(8, 8)
        for n, c in ((7, 8), (8, 9), (12, 12)):
            with self.assertRaises(L.StampError):
                L.check_count(n, c)
        self.assertEqual(L.pick(8, 3, "メイン"), 2)
        for v in (0, 9, True, "1"):
            with self.assertRaises(L.StampError):
                L.pick(8, v, "メイン")
        self.assertEqual(L.names(8)[:3], ["main.png", "tab.png", "01.png"])
        self.assertEqual(len(L.names(40)), 42)

    def test_zip(self):
        files = {n: b"\x89PNG" + bytes(10) for n in L.names(8)}
        data = L.make_zip(files, 8)
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(z.namelist(), L.names(8))
        self.assertTrue(all("/" not in n for n in z.namelist()))
        self.assertTrue(L.check_files(files)[0].startswith("いちばん大きい画像"))
        with self.assertRaises(L.StampError):
            L.make_zip({**files, "../x.png": b""}, 8)
        with self.assertRaises(L.StampError):
            L.check_files({"01.png": bytes(L.FILE_MAX + 1)})


if __name__ == "__main__":
    unittest.main()
