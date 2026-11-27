# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import random
import unittest

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import hdrmerge as M


def flat(v, n):
    return [[v] * n for _ in range(3)]


class Layers(unittest.TestCase):
    def test_check_layers(self):
        self.assertEqual(M.check_layers([(10, 8), (10, 8)]), (10, 8))
        for bad in ([(10, 8)], [(10, 8)] * 6, [(10, 8), (8, 10)], [(1001, 1000)] * 2):
            with self.assertRaises(M.HDRError):
                M.check_layers(bad)

    def test_reference_is_middle_brightness(self):
        self.assertEqual(M.reference_index([0.8, 0.2, 0.5]), 2)


class Pyramid(unittest.TestCase):
    def test_reduce_expand_sizes(self):
        a = [float(i) for i in range(7 * 5)]
        s, w, h = M.reduce(a, 7, 5)
        self.assertEqual((w, h, len(s)), (4, 3, 12))
        self.assertEqual(len(M.expand(s, 4, 3, 7, 5)), 35)

    def test_one_image_comes_back(self):
        rnd = random.Random(1)
        w, h = 23, 17
        im = [[rnd.random() for _ in range(w * h)] for _ in range(3)]
        out = M.fuse([im, im], w, h)
        for c in range(3):
            for a, b in zip(out[c], im[c]):
                self.assertAlmostEqual(a, b, places=9)

    def test_weights_prefer_well_exposed(self):
        w, h = 8, 8
        rnd = random.Random(2)
        mid = [[0.5 + rnd.uniform(-0.1, 0.1) * (c + 1) for _ in range(w * h)] for c in range(3)]
        dark = [[v * 0.05 for v in ch] for ch in mid]
        sh = M.shares([M.weight(dark, w, h), M.weight(mid, w, h)])
        self.assertGreater(sh[1], 0.9)


class Shift(unittest.TestCase):
    def _img(self, w, h, shift=0, k=1.0):
        px = bytearray()
        for y in range(h):
            for x in range(w):
                v = (200 if ((x - shift) // 6 + y // 6) % 2 == 0 else 30) + (x * 7 + y * 3) % 20
                v = min(255, int(v * k))
                px += bytes((v, v, v, 255))
        return bytes(px)

    def test_finds_shift_across_exposure(self):
        a = self._img(60, 40)
        b = self._img(60, 40, shift=3, k=1.2)
        dx, dy, e, e0, edge = M.find_shift(a, b, 60, 40)
        self.assertEqual((dx, dy, edge), (-3, 0, False))
        self.assertLess(e, e0)
        self.assertEqual(M.find_shift(a, self._img(60, 40, k=0.6), 60, 40)[:2], (0, 0))


class BigShift(unittest.TestCase):
    """1000×1000（ピラミッドが 3 段）でも、元の大きさで 1 画素単位に見つける。"""
    W = H = 1000

    @classmethod
    def scene(cls, sx=0, sy=0, k=1.0):
        rnd = random.Random(5)
        blocks = [[rnd.randint(20, 230) for _ in range(40)] for _ in range(40)]   # 25 画素の四角の模様
        px = bytearray(cls.W * cls.H * 4)
        for y in range(cls.H):
            for x in range(cls.W):
                xx, yy = min(max(x - sx, 0), cls.W - 1), min(max(y - sy, 0), cls.H - 1)
                v = blocks[yy // 25][xx // 25] + (xx * 7 + yy * 13) % 9
                v = min(255, int(v * k))
                i = (y * cls.W + x) * 4
                px[i] = px[i + 1] = px[i + 2] = v
                px[i + 3] = 255
        return bytes(px)

    @classmethod
    def setUpClass(cls):
        cls.base = cls.scene()

    def test_one_and_two_pixels(self):
        for sx, sy in ((1, 0), (0, 1), (2, 0), (-2, 1), (1, -2)):
            dx, dy, e, e0, edge = M.find_shift(self.base, self.scene(sx, sy, k=1.3), self.W, self.H)
            self.assertEqual((-dx, -dy, edge), (sx, sy, False), msg=(sx, sy))
            self.assertLess(e, e0)

    def test_no_shift(self):
        self.assertEqual(M.find_shift(self.base, self.scene(k=0.7), self.W, self.H)[:2], (0, 0))

    def test_beyond_range_is_flagged(self):
        dx, dy, e, e0, edge = M.find_shift(self.base, self.scene(40, 0), self.W, self.H)
        self.assertTrue(edge)
        for sx in (23, 26, 29, 40):                           # 端に当たったときの下限は、本当のずれを超えない
            dx, dy, e, e0, edge = M.find_shift(self.base, self.scene(sx, 0), self.W, self.H)
            self.assertTrue(edge and 23 <= M.shift_floor(dx, dy) <= sx, (sx, dx, dy, edge))
        self.assertEqual(M.shift_floor(-6, 2), 6)
        self.assertEqual(M.shift_limit(self.W, self.H), 24)
        self.assertEqual((M.shift_limit(256, 100), M.shift_limit(257, 100), M.shift_limit(1000, 1000)), (6, 12, 24))


if __name__ == "__main__":
    unittest.main()
