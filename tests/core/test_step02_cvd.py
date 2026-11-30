# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-20（色覚シミュレーション）の計算のテスト。GIMP なしで動く。

期待する値は、libDaltonLens（C、パブリックドメイン）を 2026-11-17 にコンパイルして出した値。
libDaltonLens は 0.5 を足さずに切り捨てるので、四捨五入するこのツールとは 1 だけずれることがある。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import cvd  # noqa: E402
from gpm_core.cvd import CvdError  # noqa: E402

# (型, 強さ, 元, libDaltonLens の結果)
REF = [
    ("p", 1.0, (255, 0, 0), (94, 94, 12)),
    ("p", 1.0, (31, 119, 180), (113, 113, 179)),
    ("d", 1.0, (214, 39, 40), (126, 126, 19)),
    ("d", 1.0, (44, 160, 44), (138, 138, 50)),
    ("d", 0.5, (255, 127, 14), (220, 154, 0)),
    ("t", 1.0, (0, 255, 0), (120, 233, 255)),
    ("t", 1.0, (255, 0, 255), (239, 101, 122)),
    ("t", 1.0, (31, 119, 180), (0, 125, 152)),
    ("t", 0.5, (200, 50, 120), (198, 56, 104)),
]


class TestCvd(unittest.TestCase):
    def test_matches_libdaltonlens(self):
        for kind, sev, src, ref in REF:
            got = cvd.simulate(src, kind, sev)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(got, ref)), 1, (kind, sev, src, got, ref))

    def test_gray_and_extremes(self):
        for k in "pdt":
            self.assertEqual(cvd.simulate((255, 255, 255), k), (255, 255, 255))
            self.assertEqual(cvd.simulate((0, 0, 0), k), (0, 0, 0))
        self.assertEqual(cvd.simulate((128, 128, 128), "p"), (128, 128, 128))
        self.assertEqual(cvd.simulate((128, 128, 128), "d"), (128, 128, 128))

    def test_linear_vs_naive(self):
        red = (0xE6, 0x00, 0x12)
        self.assertEqual(cvd.simulate(red, "p"), (0x54, 0x54, 0x18))
        self.assertEqual(cvd.simulate_naive(red, "p"), (0x1A, 0x1A, 0x13))
        self.assertLess(cvd.lab(cvd.simulate_naive(red, "p"))[0], cvd.lab(cvd.simulate(red, "p"))[0] - 15)

    def test_encode_decode(self):
        for v in range(256):
            self.assertEqual(cvd._enc(cvd._LIN[v]), v)
        self.assertEqual(cvd._enc(-0.1), 0)
        self.assertEqual(cvd._enc(1.2), 255)

    def test_bytes_keeps_alpha(self):
        data = bytes([214, 39, 40, 7, 255, 255, 255, 0])
        out = cvd.simulate_bytes(data, "d", 1.0, bpp=4)
        self.assertEqual(out[3], 7)
        self.assertEqual(out[7], 0)
        self.assertEqual(tuple(out[0:3]), cvd.simulate((214, 39, 40), "d"))
        with self.assertRaises(CvdError):
            cvd.simulate_bytes(data, "x")
        with self.assertRaises(CvdError):
            cvd.simulate_bytes(data, "p", 0.0)

    def test_lab_and_delta(self):
        self.assertAlmostEqual(cvd.lab((255, 255, 255))[0], 100.0, places=1)
        self.assertAlmostEqual(cvd.lab((0, 0, 0))[0], 0.0, places=6)
        self.assertAlmostEqual(cvd.delta_e((10, 20, 30), (10, 20, 30)), 0.0)
        self.assertGreater(cvd.delta_e((0, 0, 0), (255, 255, 255)), 99)

    def test_palette_and_confusable(self):
        data = bytes([214, 39, 40] * 120 + [44, 160, 44] * 79 + [1, 2, 3])
        pal = cvd.palette(data)
        self.assertEqual([c for c, _ in pal], [(214, 39, 40), (44, 160, 44)])   # 1% に届かない色は数えない
        self.assertAlmostEqual(pal[0][1], 0.6)
        pairs = cvd.confusable([c for c, _ in pal], "d")
        self.assertEqual(len(pairs), 1)
        self.assertIn("2型（D型）：#D62728 と #2CA02C", cvd.pair_line("d", pairs[0]))
        self.assertEqual(cvd.confusable([c for c, _ in pal], "d", 0.5), [])
        with self.assertRaises(CvdError):
            cvd.palette(b"")

    def test_checks_and_layout(self):
        self.assertEqual(cvd.check_panel(480), 480)
        for bad in (159, 1201):
            with self.assertRaises(CvdError):
                cvd.check_panel(bad)
        with self.assertRaises(CvdError):
            cvd.check_severity(1.1)
        self.assertEqual(cvd.fit(900, 600, 480), (480, 320))
        self.assertEqual(cvd.fit(400, 300, 480), (400, 300))          # 広げない
        self.assertEqual(cvd.fit(10, 5000, 480), (1, 480))
        W, H, pos = cvd.layout(480, 320, 4)
        self.assertEqual((W, H), (16 + 2 * 496, 16 + 2 * 376))
        self.assertEqual(pos[3], (16 + 496, 16 + 40 + 376))
        W, H, pos = cvd.layout(100, 100, 1)
        self.assertEqual(len(pos), 1)
        self.assertIn("2色覚（いちばん強い場合）", cvd.describe(["p"], 1.0, (1, 1)))
        self.assertIn("強さ 0.5", cvd.describe(["p", "d"], 0.5, (1, 1)))


if __name__ == "__main__":
    unittest.main()
