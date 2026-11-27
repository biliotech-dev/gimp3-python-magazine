# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-42 リピート柄（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import repeat as R  # noqa: E402


def compose(layout, tile):
    """柄（2 次元の値の表）から、pieces どおりに柄の単位を作る（はみ出しは切る）。"""
    h, w = len(tile), len(tile[0])
    W, H = R.unit_size(layout, w, h)
    out = [[None] * W for _ in range(H)]
    for px, py in R.pieces(layout, w, h):
        for y in range(h):
            for x in range(w):
                if 0 <= px + x < W and 0 <= py + y < H:
                    out[py + y][px + x] = tile[y][x]
    return out


def pattern(layout, tile, X, Y):
    """ずらして敷きつめた本当の柄の (X, Y) の値。"""
    h, w = len(tile), len(tile[0])
    d = R.shift_of(layout, w, h)
    if layout == "half_drop":
        col = X // w
        return tile[(Y - d * (col % 2)) % h][X % w]
    if layout == "half_brick":
        row = Y // h
        return tile[Y % h][(X - d * (row % 2)) % w]
    return tile[Y % h][X % w]


class TestRepeat(unittest.TestCase):
    def test_unit_matches_pattern(self):
        for w, h in ((8, 8), (9, 11), (12, 10)):
            tile = [[(x, y) for x in range(w)] for y in range(h)]
            for layout in R.LAYOUTS:
                u = compose(layout, tile)
                W, H = len(u[0]), len(u)
                self.assertTrue(all(v is not None for row in u for v in row), (layout, w, h))   # すき間がない
                for Y in range(3 * H):                                                        # 単位をグリッドで並べると、本当の柄と同じ
                    for X in range(3 * W):
                        self.assertEqual(u[Y % H][X % W], pattern(layout, tile, X, Y), (layout, w, h, X, Y))

    def test_sizes_and_refuse(self):
        self.assertEqual(R.unit_size("half_drop", 120, 80), (240, 80))
        self.assertEqual(R.unit_size("half_brick", 120, 80), (120, 160))
        self.assertEqual(R.unit_size("grid", 120, 80), (120, 80))
        self.assertEqual(R.shift_of("half_drop", 120, 81), 40)
        self.assertEqual(len(R.notes("half_drop", 120, 81)), 1)
        self.assertEqual(R.notes("half_drop", 121, 80), [])
        for args in (("diamond", 10, 10), ("grid", 7, 10), ("grid", 10, 1001), ("half_drop", 0, 10)):
            with self.assertRaises(R.RepeatError, msg=args):
                R.unit_size(*args)

    def test_roll_and_pairs(self):
        line = bytes(range(12))                      # 3 画素
        self.assertEqual(R.roll(line, 1), bytes([8, 9, 10, 11, 0, 1, 2, 3, 4, 5, 6, 7]))
        self.assertEqual(R.roll(line, 3), line)
        self.assertEqual(R.roll(line, 0), line)
        self.assertEqual(R.seam_pairs("half_drop", 10, 20), (10, 0))
        self.assertEqual(R.seam_pairs("half_brick", 10, 20), (0, 5))


if __name__ == "__main__":
    unittest.main()
