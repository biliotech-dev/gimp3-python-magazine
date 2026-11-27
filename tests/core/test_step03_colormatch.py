# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-10 カラーの適用：colormatch（AI ではない手元の計算。ネットなし）
import random, unittest
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import colormatch as C


def solid(rgb, n=100, a=255):
    return bytes((*rgb, a)) * n


class Lab(unittest.TestCase):
    def test_round_trip(self):
        rnd = random.Random(2)
        for _ in range(500):
            c = tuple(rnd.randint(0, 255) for _ in range(3))
            self.assertEqual(C.to_rgb(*C.to_lab(*c)), c)

    def test_known_values(self):
        l, a, b = C.to_lab(255, 255, 255)
        self.assertAlmostEqual(l, 100, places=3)
        self.assertAlmostEqual(a, 0, places=3)
        self.assertAlmostEqual(b, 0, places=3)
        self.assertAlmostEqual(C.to_lab(128, 128, 128)[0], 53.59, places=1)


class Stats(unittest.TestCase):
    def test_mask_and_alpha(self):
        px = solid((255, 0, 0), 2) + solid((0, 0, 255), 2) + solid((0, 0, 0), 2, a=0)
        s = C.stats(px, mask=bytes([255, 255, 0, 0, 255, 255]))
        self.assertEqual(s["count"][0], 2)
        self.assertEqual(C.stats(px, skip_transparent=False)["count"][0], 6)
        with self.assertRaises(C.ColorMatchError):
            C.stats(px, mask=bytes(6))

    def test_sampling_limit(self):
        s = C.stats(solid((10, 20, 30), C.SAMPLE * 3))
        self.assertLessEqual(s["count"][0], C.SAMPLE + 1)


class MaskAlpha(unittest.TestCase):
    def test_mask_multiplies_alpha(self):
        px = bytes([10, 20, 30, 255, 40, 50, 60, 255, 70, 80, 90, 128])
        out = C.mask_alpha(px, bytes([0, 255, 255]))
        self.assertEqual(list(out[3::4]), [0, 255, 128])
        self.assertEqual(out[0:3], px[0:3])           # 色は変えない
        self.assertIs(C.mask_alpha(px, None), px)
        self.assertEqual(C.stats(out)["count"][0], 2)
        with self.assertRaises(ValueError):
            C.mask_alpha(px, bytes([0, 255]))


class Plan(unittest.TestCase):
    def test_ratio_clamped(self):
        flat = {"mean": [50, 0, 0], "std": [0.1, 0.0, 0.2]}
        wide = {"mean": [60, 20, 30], "std": [40, 40, 40]}
        for k, d in C.plan(flat, wide):
            self.assertLessEqual(k, C.RATIO[1])
        for k, d in C.plan(wide, flat):
            self.assertGreaterEqual(k, C.RATIO[0])
        with self.assertRaises(ZeroDivisionError):
            C.plan(flat, wide, limit=False)

    def test_identity(self):
        s = {"mean": [50, 1, 2], "std": [10, 5, 5]}
        self.assertEqual(C.plan(s, s), [(1.0, 0.0)] * 3)


class Apply(unittest.TestCase):
    def test_zero_strength_and_identity(self):
        rnd = random.Random(3)
        px = bytes(c for _ in range(300) for c in (rnd.randint(0, 255), rnd.randint(0, 255), rnd.randint(0, 255), 255))
        self.assertEqual(C.apply(px, [(3.0, 10.0)] * 3, 0.0), px)
        self.assertEqual(C.apply(px, [(1.0, 0.0)] * 3, 1.0), px)

    def test_moves_toward_reference_and_keeps_alpha(self):
        src = solid((128, 128, 128), 10, a=77)
        out = C.apply(src, [(1.0, 0.0), (1.0, 20.0), (1.0, 40.0)], 1.0)
        self.assertEqual(out[3], 77)
        l, a, b = C.to_lab(*out[:3])
        self.assertAlmostEqual(a, 20, delta=1.5)
        self.assertAlmostEqual(b, 40, delta=1.5)

    def test_lightness_off(self):
        out = C.apply(solid((128, 128, 128), 4), [(1.0, 20.0), (1.0, 0.0), (1.0, 0.0)], 1.0, lightness=False)
        self.assertEqual(out[:3], bytes((128, 128, 128)))

    def test_limits(self):
        with self.assertRaises(C.ColorMatchError):
            C.check_size(2001, 2000)
        for s in (-0.1, 1.1, True):
            with self.assertRaises(C.ColorMatchError):
                C.check_strength(s)


if __name__ == "__main__":
    unittest.main()
