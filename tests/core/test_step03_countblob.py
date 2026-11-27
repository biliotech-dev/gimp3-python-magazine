# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import countblob as C  # noqa: E402


def grid(rows):
    w = len(rows[0])
    return bytearray(1 if c == "#" else 0 for r in rows for c in r), w, len(rows)


class TestCountBlob(unittest.TestCase):
    def test_components_and_connectivity(self):
        m, w, h = grid(["#...#",
                        ".#..#",
                        "..#..",
                        ".....",
                        "##..#"])
        self.assertEqual(len(C.components(m, w, h, 8)), 4)       # ななめ 3 画素は 1 つ
        self.assertEqual(len(C.components(m, w, h, 4)), 6)       # 4 方向だと 3 つに分かれる
        b = C.components(m, w, h, 8)[0]
        self.assertEqual((b.area, b.x0, b.y0, b.x1, b.y1, b.cx, b.cy), (3, 0, 0, 2, 2, 1.0, 1.0))
        u, w2, h2 = grid(["#.#",
                          "###"])                                 # U の形：あとでつながる
        self.assertEqual(len(C.components(u, w2, h2, 4)), 1)
        with self.assertRaises(C.CountError):
            C.components(m, w, h, 6)
        with self.assertRaises(C.CountError):
            C.components(bytearray(3), 2, 2)

    def test_threshold_and_mask(self):
        gray = bytes([10] * 30 + [240] * 70)
        t = C.otsu(gray)
        self.assertTrue(10 < t <= 240)
        self.assertEqual(sum(C.make_mask(gray, t)), 30)
        self.assertEqual(sum(C.make_mask(gray, t, dark=False)), 70)
        for bad in (0, 256):
            with self.assertRaises(C.CountError):
                C.make_mask(gray, bad)

    def test_small_suspects_order_scale(self):
        blobs = [C.Blob(a, 0, 0, 0, 0, cx, cy) for a, cx, cy in
                 ((100, 50, 10), (2, 5, 5), (110, 10, 12), (95, 30, 50), (240, 80, 51))]
        kept, removed = C.drop_small(blobs, 20)
        self.assertEqual((len(kept), removed), (4, 1))
        self.assertEqual(C.suspects(kept), [4])                   # 240 は中央値 105 の 1.8 倍以上
        self.assertEqual(C.suspects(kept[:2]), [])
        self.assertEqual([b.area for b in C.number_order(kept)], [110, 100, 95, 240])
        self.assertEqual(C.analysis_scale(1000, 1000), 1)
        self.assertEqual(C.analysis_scale(4000, 3000), 2)
        with self.assertRaises(C.CountError):
            C.components(bytearray(4_000_001), 4_000_001, 1)


if __name__ == "__main__":
    unittest.main()
