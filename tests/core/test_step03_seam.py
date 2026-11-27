# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-6 コンテンツに応じて縮める：core.seam（GIMP なし）
import random, unittest
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import seam as S

W, H = 60, 40


def scene():
    rnd = random.Random(5)
    out, prot = bytearray(), bytearray()
    for y in range(H):
        for x in range(W):
            if (x - 30) ** 2 + (y - 20) ** 2 <= 10 ** 2:
                out += bytes((20, 20, 20, 255))
            else:
                g = 160 + rnd.randint(-50, 50)
                out += bytes((g, g, g, 255))
            prot.append(255 if (x - 30) ** 2 + (y - 20) ** 2 <= 12 ** 2 else 0)
    return bytes(out), bytes(prot)


class Plan(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(S.plan(100, 80, 70, 60), (30, 20))

    def test_refuse(self):
        for args in ((100, 80, 120, 80), (100, 80, 49, 80), (100, 80, 100, 39), (100, 80, 70.0, 80),
                     (100, 80, True, 80)):
            with self.assertRaises(S.SeamError):
                S.plan(*args)

    def test_work_limit(self):
        with self.assertRaises(S.SeamError):
            S.plan(3000, 2000, 2000, 2000)


class Carve(unittest.TestCase):
    def test_round_trip_rows(self):
        d, _ = scene()
        self.assertEqual(S.from_rows(S.to_rows(d, W, H)), d)

    def test_seam_is_connected(self):
        d, _ = scene()
        e = S.energy(S.luminance(S.to_rows(d, W, H)))
        s = S.find_seam(e)
        self.assertEqual(len(s), H)
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(s, s[1:])))

    def test_seam_follows_low_energy(self):
        e = [[9.0] * 5 for _ in range(4)]
        for y in range(4):
            e[y][3] = 0.0
        self.assertEqual(S.find_seam(e), [3, 3, 3, 3])

    def test_protect_keeps_circle(self):
        d, p = scene()
        self.assertEqual(S.dark_span(d, W, H, 20), 21)
        self.assertEqual(S.dark_span(S.carve(d, W, H, 40, H, p), 40, H, 20), 21)
        self.assertLess(S.dark_span(S.carve(d, W, H, 40, H), 40, H, 20), 21)

    def test_dark_box(self):
        d, p = scene()
        b = S.dark_box(S.carve(d, W, H, 40, H, p), 40, H)
        self.assertEqual((b["width"], b["height"], b["tallest"], b["widest"]), (21, 21, 21, 21))
        self.assertEqual(S.dark_box(bytes([255] * (W * H * 4)), W, H)["width"], 0)

    def test_height(self):
        d, p = scene()
        out = S.carve(d, W, H, W, 30, p)
        self.assertEqual(len(out), W * 30 * 4)

    def test_mask_size_checked(self):
        d, _ = scene()
        with self.assertRaises(S.SeamError):
            S.carve(d, W, H, 50, H, b"\0" * 10)

    def test_wrong_data_length(self):
        with self.assertRaises(S.SeamError):
            S.to_rows(b"\0" * 7, W, H)


if __name__ == "__main__":
    unittest.main()
