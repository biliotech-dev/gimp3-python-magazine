# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-60 和柄パターンの部品のテスト（GIMP なしで動く）。AI は使わない
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import wagara as W  # noqa: E402


class TestWagara(unittest.TestCase):
    def test_sizes_and_limits(self):
        self.assertEqual(W.tile_size("asanoha", 120), (120, 208))
        self.assertEqual(W.tile_size("asanoha", 17), (16, 28))          # 奇数は偶数にそろえる
        self.assertEqual(W.tile_size("seigaiha", 120), (120, 60))
        self.assertEqual(W.tile_size("ichimatsu", 64), (64, 64))
        self.assertAlmostEqual(W.naive_asanoha_height(120), 207.846, places=3)
        for bad in (15, 257, True, 1.5, "120"):
            with self.assertRaises(W.WagaraError):
                W.check_size(bad)
        for bad in (0, 13):
            with self.assertRaises(W.WagaraError):
                W.check_line(bad)
        with self.assertRaises(W.WagaraError):
            W.check_canvas(3001, 100)
        with self.assertRaises(W.WagaraError):
            W.check_pattern("../asanoha")
        self.assertEqual(W.check_color("#1f3a5f"), "#1F3A5F")
        for bad in ("1F3A5F", "#1F3A5", "#1F3A5FFF", "red", "#1F3A5\u202e", None):
            with self.assertRaises(W.WagaraError):
                W.check_color(bad)

    def test_asanoha_is_periodic(self):
        s, (tw, th) = 120, W.tile_size("asanoha", 120)
        segs = W.asanoha_segments(s, th, tw, th)
        keys = {tuple(sorted(((round(a[0], 3), round(a[1], 3)), (round(b[0], 3), round(b[1], 3))))) for a, b in segs}
        # タイルの中にある線は、横に tw、縦に th ずらしても線の集まりに入っている（＝つなぎ目がない）
        inside = [(a, b) for a, b in segs if 0 <= min(a[0], b[0]) and max(a[0], b[0]) <= tw
                  and 0 <= min(a[1], b[1]) and max(a[1], b[1]) <= th]
        self.assertGreater(len(inside), 10)
        for a, b in inside:
            for dx, dy in ((tw, 0), (0, th)):
                k = tuple(sorted(((round(a[0] + dx, 3), round(a[1] + dy, 3)), (round(b[0] + dx, 3), round(b[1] + dy, 3)))))
                self.assertIn(k, keys)
        # 1 つの三角は、辺 3 本と重心への線 3 本。重心への線の長さは 辺 ÷ √3 ぐらい
        lens = sorted(round(math.dist(a, b), 1) for a, b in inside)
        self.assertIn(120.0, lens)
        self.assertTrue(any(abs(l - 120 / math.sqrt(3)) < 1.0 for l in lens))
        # 失敗の例：本当の高さ（207.8…）でくり返すと、整数のタイル（208）と 0.15 画素ずつずれていく
        self.assertAlmostEqual(th - W.naive_asanoha_height(s), 0.154, places=3)

    def test_seigaiha_ichimatsu_tile(self):
        cs = W.seigaiha_circles(120, 3)
        self.assertEqual(cs[0][2], 60.0)
        self.assertEqual([c[2] for c in cs[:6]], [60.0, 50.0, 40.0, 30.0, 20.0, 10.0])   # 小数のくずがない
        self.assertEqual([c[3] for c in cs[:6]], [0, 1, 0, 1, 0, 1])
        ys = [c[1] for c in cs]
        self.assertEqual(ys, sorted(ys))                                  # 上の段から順に描く
        self.assertEqual(W.ichimatsu_squares(64), [(0, 0, 32), (32, 32, 32)])
        tile = bytes([1, 2, 3, 255, 9, 9, 9, 255,
                      4, 5, 6, 255, 7, 7, 7, 255])
        out = W.tile_canvas(tile, 2, 2, 64, 65)
        self.assertEqual(len(out), 64 * 65 * 4)
        self.assertEqual(out[:8], tile[:8])
        self.assertEqual(out[64 * 4 * 64:64 * 4 * 64 + 8], tile[:8])      # 65 行目はタイルの 1 行目に戻る
        with self.assertRaises(W.WagaraError):
            W.tile_canvas(tile[:-1], 2, 2, 64, 64)
        self.assertEqual(W.seam_error(tile[:8], tile[8:16]), 0)               # 差が 24 までは同じ色とみなす
        self.assertEqual(W.seam_error(tile[:8], bytes([200, 2, 3, 255, 9, 9, 9, 255])), 1)
        self.assertEqual(W.file_names("seigaiha", 120, 1200, 630),
                         ("wagara-seigaiha-tile-120x60.png", "wagara-seigaiha-1200x630.png"))


if __name__ == "__main__":
    unittest.main()
