# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-49 商品のメイン画像の目安チェック（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import mainimage as M

W = M.WHITE


def board(w, h, rects, bg=W):
    px = bytearray(bg * (w * h))
    for (x0, y0, x1, y1, c) in rects:
        for y in range(y0, y1):
            for x in range(x0, x1):
                px[(y * w + x) * 4:(y * w + x) * 4 + 4] = c
    return bytes(px)


class MainImageTest(unittest.TestCase):
    def test_box(self):
        px = board(10, 6, [(2, 1, 9, 5, b"\x10\x20\x30\xff")])
        self.assertEqual(M.white_box(px, 10, 6), ((2, 1, 9, 5), 0))
        self.assertEqual(M.white_box(board(4, 4, []), 4, 4), (None, 0))
        px = board(4, 4, [(3, 3, 4, 4, b"\xff\xff\xff\x00"), (0, 0, 1, 1, b"\xff\xff\xfe\xff")])
        self.assertEqual(M.white_box(px, 4, 4), ((0, 0, 4, 4), 1))
        with self.assertRaises(M.MainImageError):
            M.white_box(b"\xff" * 12, 2, 2)

    def test_edge(self):
        e = M.edge_stats(W * 4 + b"\xfa\xfa\xfa\xff" * 3 + b"\x00\x00\x00\xff" + b"\xff\xff\xff\x80")
        self.assertEqual((e.total, e.white, e.near, e.other, e.clear, e.top), (9, 4, 3, 1, 1, (250, 250, 250)))

    def test_judge(self):
        r = M.Rules()
        lines, bad = M.judge(1000, 1000, 1, M.edge_stats(W * 8), (100, 60, 900, 940), 0, 10 ** 6, r, "a.jpg")
        self.assertEqual(bad, 0)
        self.assertIn("大きい方 88%", lines[2])
        lines, bad = M.judge(800, 800, 1, M.edge_stats(W * 8), (200, 200, 600, 600), 0, 640000, r, "a.png")
        self.assertEqual(bad, 1)
        self.assertTrue(lines[0].startswith("△ 長辺 800px"))
        self.assertTrue(lines[2].startswith("× 商品の大きさ"))
        lines, bad = M.judge(400, 300, 1, M.edge_stats(b"\xfa\xfa\xfa\xff" * 8), None, 0, 120000, r, None)
        self.assertEqual(bad, 2)
        self.assertTrue(any("測りませんでした" in s for s in lines))
        self.assertTrue(any("まだファイルに" in s for s in lines))
        lines, _ = M.judge(2000, 2000, 2, M.edge_stats(W * 8), (10, 10, 990, 990), 0, 10 ** 6, r, "a.webp")
        self.assertIn("1960×1960px（位置 20,20）", lines[2])
        self.assertTrue(any("JPEG・PNG・TIFF・GIF ではありません" in s for s in lines))

    def test_rules(self):
        self.assertEqual(M.make_rules(500, 1000, 10000, 85), M.Rules())
        for bad in ((0, 1000, 10000, 85), (1200, 1000, 10000, 85), (500, 1000, 10000, 101)):
            with self.assertRaises(M.MainImageError):
                M.make_rules(*bad)
        self.assertEqual(M.analysis_scale(3000, 3000), 2)
        self.assertEqual(M.file_kind("x.JPEG"), "JPEG")

    def test_naive(self):
        px = board(10, 10, [(0, 0, 10, 10, b"\xfa\xfa\xfa\xff")])
        self.assertEqual(M.naive_white_ratio(px), 1.0)
        self.assertEqual(M.naive_fill(board(10, 10, [(2, 2, 4, 4, b"\x00\x00\x00\xff")])), 0.04)


if __name__ == "__main__":
    unittest.main()
