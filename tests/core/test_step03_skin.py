# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-8 肌をなめらかに：skin（AI ではない手元の計算。ネットなし）
import random, unittest
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import skin

SKIN = (220, 165, 135)
WALL = (90, 110, 140)


def img(w, h, f):
    return bytes(c for y in range(h) for x in range(w) for c in (*f(x, y), 255))


class Check(unittest.TestCase):
    def test_limits(self):
        skin.check(1000, 1000, 3, 10, 0.8)
        with self.assertRaises(skin.SkinError):
            skin.check(1001, 1000, 3, 10, 0.8)
        for d, s, k in ((0, 10, 0.5), (3, 61, 0.5), (3, 3, 0.5), (3, 10, 1.5), (3, 10, True), (2.0, 10, 0.5)):
            with self.assertRaises(skin.SkinError):
                skin.check(10, 10, d, s, k)


class Color(unittest.TestCase):
    def test_skin_colors(self):
        self.assertTrue(skin.is_skin(*SKIN))
        self.assertTrue(skin.is_skin(215, 170, 140))         # 肌に近い色の壁も、色だけでは肌になる
        for c in (WALL, (45, 45, 55), (255, 255, 255), (20, 10, 8), (60, 200, 60)):
            self.assertFalse(skin.is_skin(*c), c)

    def test_mask_needs_skin_and_selection(self):
        px = img(10, 4, lambda x, y: SKIN if x < 6 else WALL)
        sel = bytes(255 if x >= 3 else 0 for y in range(4) for x in range(10))
        m = skin.skin_mask(px, 10, 4, sel, soft=0)
        self.assertEqual([m[x] for x in range(10)], [0, 0, 0, 255, 255, 255, 0, 0, 0, 0])
        self.assertEqual(skin.skin_mask(px, 10, 4, sel, use_color=False, soft=0)[8], 255)

    def test_soft_edge_only_inside(self):
        px = img(12, 3, lambda x, y: SKIN if x < 6 else WALL)
        m = skin.skin_mask(px, 12, 3, None, soft=2)
        self.assertTrue(all(v == 0 for v in m[6:12]))
        self.assertTrue(0 < m[5] < 255 and m[0] > m[5])


class Smooth(unittest.TestCase):
    def scene(self, w=40, h=30):
        rnd = random.Random(1)
        noise = [rnd.randint(-6, 6) for _ in range(w * h)]
        return img(w, h, lambda x, y: tuple(max(0, min(255, int(c + 12 * ((x // 10) % 2) + noise[y * w + x])))
                                            for c in SKIN))

    def test_zero_mask_is_identical(self):
        px = self.scene()
        self.assertEqual(skin.smooth(px, 40, 30, [0] * 1200), px)

    def test_blotch_down_texture_kept(self):
        px = self.scene()
        region = [True] * 1200
        out = skin.smooth(px, 40, 30, [255] * 1200, 2, 10, 1.0)
        a, b = skin.measure(px, 40, 30, region), skin.measure(out, 40, 30, region)
        self.assertLess(b["blotch"], a["blotch"] / 2)
        self.assertAlmostEqual(a["texture"], b["texture"], delta=0.5)
        naive = skin.blur_all(px, 40, 30, [255] * 1200, 10)
        self.assertLess(skin.measure(naive, 40, 30, region)["texture"], a["texture"] / 3)

    def test_masked_mean_ignores_zero_weight(self):
        v = [100.0] * 5 + [0.0] * 5
        out = skin.masked_mean(v, [1.0] * 5 + [0.0] * 5, 10, 1, 3)
        self.assertTrue(all(abs(x - 100) < 1e-9 for x in out[:5]))


class Separate(unittest.TestCase):
    def test_exact_vs_8bit(self):
        c = [45] * 9 + [255] + [45] * 9 + [220] * 6
        lo, hi = skin.separate(c, 25, 1, 3)
        self.assertEqual([int(round(lo[i] + hi[i])) for i in range(25)], c)
        lo8, hi8 = skin.separate_8bit(c, 25, 1, 3)
        back = skin.join_8bit(lo8, hi8)
        n, worst = skin.count_diff(c, back)
        self.assertEqual(n, 1)
        self.assertGreater(worst, 50)

    def test_measure_empty(self):
        self.assertEqual(skin.measure(bytes(16), 2, 2, [False] * 4), {"texture": 0.0, "blotch": 0.0})


if __name__ == "__main__":
    unittest.main()
