# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-5 ピントの合ったところを選ぶ：core.focus（GIMP なし）
import unittest
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import focus as F

W, H, BOX = 80, 60, (25, 15, 30, 30)


def scene(dim=1.0):
    sharp = [230 if (x // 3 + y // 3) % 2 else 60 for y in range(H) for x in range(W)]
    soft = F.box_mean(sharp, W, H, 3)
    out = bytearray()
    for y in range(H):
        for x in range(W):
            inside = BOX[0] <= x < BOX[0] + BOX[2] and BOX[1] <= y < BOX[1] + BOX[3]
            v = round((sharp if inside else soft)[y * W + x] * dim)
            out += bytes((v, v, v, 255))
    return bytes(out)


class Focus(unittest.TestCase):
    def test_finds_sharp_box(self):
        m, info = F.focus_mask(scene(), W, H)
        inside, outside = F.coverage(m, W, BOX)
        self.assertGreater(inside, 0.9)
        self.assertLess(outside, 0.05)
        self.assertEqual(F.pieces(m, W, H), 1)

    def test_dark_photo_still_found(self):
        m, _ = F.focus_mask(scene(0.15), W, H)
        self.assertGreater(F.coverage(m, W, BOX)[0], 0.9)
        self.assertEqual(F.coverage(F.focus_mask_fixed(scene(0.15), W, H), W, BOX)[0], 0)

    def test_flat_photo_selects_nothing(self):
        m, info = F.focus_mask(bytes([128, 128, 128, 255]) * (W * H), W, H)
        self.assertEqual(info["selected"], 0)

    def test_transparent_not_selected(self):
        d = bytearray(scene())
        for i in range(3, len(d), 4):
            d[i] = 0
        m, info = F.focus_mask(bytes(d), W, H)
        self.assertEqual(info["selected"], 0)

    def test_shift_range(self):
        for s in (-51, 51, True, "0"):
            with self.assertRaises(F.FocusError):
                F.focus_mask(scene(), W, H, s)

    def test_wrong_length(self):
        with self.assertRaises(F.FocusError):
            F.gray(b"\0" * 10, W, H)

    def test_box_mean_matches_simple(self):
        v = [float((x * 7 + y * 3) % 11) for y in range(5) for x in range(6)]
        got = F.box_mean(v, 6, 5, 1)
        want = sum(v[j * 6 + i] for j in (0, 1) for i in (0, 1)) / 4
        self.assertAlmostEqual(got[0], want)

    def test_drop_small(self):
        m = bytearray(W * H)
        m[0] = 255
        for i in range(10 * W, 20 * W):
            m[i] = 255
        F.drop_small(m, W, H, 50)
        self.assertEqual(m[0], 0)
        self.assertEqual(m[15 * W], 255)

    def test_analysis_size(self):
        self.assertEqual(F.analysis_size(3200, 2400), (640, 480))
        self.assertEqual(F.analysis_size(300, 200), (300, 200))


if __name__ == "__main__":
    unittest.main()
