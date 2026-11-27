# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import decal as D  # noqa: E402


class TestDecal(unittest.TestCase):
    def test_luma_blur(self):
        self.assertEqual(D.luma(bytes([255, 255, 255, 0, 0, 0, 255, 0, 0])), [255, 0, 76])
        g = D.box_blur([0, 0, 90, 0, 0], 5, 1, 1)
        self.assertEqual(g, [0.0, 30.0, 30.0, 30.0, 0.0])
        self.assertEqual(D.box_blur([5, 6], 2, 1, 0), [5.0, 6.0])
        with self.assertRaises(D.DecalError):
            D.box_blur([1], 1, 1, D.MAX_BLUR + 1)

    def test_shading_is_relative_to_median(self):
        dark = [40] * 8 + [20, 60]                       # 紺の布：中央値 40
        f = D.shading(dark, 1.0)
        self.assertEqual(f[0], 1.0)                       # ふつうのところは、絵の色のまま
        self.assertEqual((f[8], f[9]), (0.5, 1.5))        # しわの影は半分、光は 1.5 倍
        self.assertEqual(D.shading(dark, 0.0), [1.0] * 10)
        self.assertEqual(D.shading([200, 0, 200], 1.0)[1], 0.2)    # 暗すぎても 0.2 まで
        for bad in (-0.1, 1.1):
            with self.assertRaises(D.DecalError):
                D.shading(dark, bad)

    def test_shifts_and_apply(self):
        w, h = 5, 1
        gray = [0, 0, 100, 200, 200]
        dx, dy = D.shifts(gray, w, h, 2)
        self.assertEqual(max(map(abs, dx)), 2.0)
        self.assertEqual(dy, [0.0] * 5)
        self.assertEqual(D.shifts(gray, w, h, 0), ([0.0] * 5, [0.0] * 5))
        rough = [100, 101, 100, 99, 100]                     # しわのない布のざらつき（坂は 1 まで）
        rx, _ = D.shifts(rough, 5, 1, 4)
        self.assertAlmostEqual(max(map(abs, rx)), 4 * 1 / D.FULL_SLOPE)   # 最大の 4 画素までふくらまない（約 1.1 画素）
        shallow = [100, 98, 96, 94, 92]                      # 浅いしわ（坂 2）は、ゆがみも半分くらい
        sx, _ = D.shifts(shallow, 5, 1, 4)
        self.assertAlmostEqual(max(map(abs, sx)), 4 * 2 / D.FULL_SLOPE)
        with self.assertRaises(D.DecalError):
            D.shifts(gray, w, h, D.MAX_SHIFT + 1)
        art = bytes([10, 20, 30, 255, 200, 200, 200, 255, 0, 0, 0, 0, 1, 1, 1, 255, 9, 9, 9, 255])
        out = D.apply(art, w, h, [1.0, 2.0, 1.0, 1.0, 1.0], [0.0, 1.0, 0, 0, 0], [0.0] * 5)
        self.assertEqual(list(out[:8]), [10, 20, 30, 255, 20, 40, 60, 255])       # 2 番目は 1 つ左を、2 倍に
        self.assertEqual(art[4:8], bytes([200, 200, 200, 255]))                     # 元は変えない
        with self.assertRaises(D.DecalError):
            D.apply(art, w, h, [1.0], [0.0], [0.0])
        with self.assertRaises(D.DecalError):
            D.check_region(2000, 1001)


if __name__ == "__main__":
    unittest.main()
