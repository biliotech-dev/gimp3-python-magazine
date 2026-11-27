# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import recompose as R  # noqa: E402


class TestRecompose(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(R.parse_ratios("1:1, 9:16、4：5 2:2 16x9"), [(1, 1), (9, 16), (4, 5), (16, 9)])
        for bad in ("", "1:0", "abc", "100:1", "1:1:1", ",".join(f"{i}:1" for i in range(1, 8))):
            with self.assertRaises(R.RecomposeError):
                R.parse_ratios(bad)

    def test_sizes(self):
        self.assertEqual(R.crop_size(480, 270, 9, 16), (151, 270))
        self.assertEqual(R.crop_size(480, 270, 1, 1), (270, 270))
        self.assertEqual(R.crop_size(270, 480, 16, 9), (270, 151))
        self.assertEqual(R.pad_size(480, 270, 9, 16), (480, 854))
        self.assertEqual(R.pad_size(270, 480, 16, 9), (854, 480))
        self.assertEqual(R.analysis_scale(4000, 3000), 10)
        self.assertEqual(R.analysis_scale(300, 200), 1)

    def test_window(self):
        w, h = 10, 2
        gray = [0, 0, 0, 0, 0, 0, 0, 0, 90, 0] * 2           # 目立つのは右のほう
        e = R.energy(gray, w, h)
        self.assertEqual(R.best_window(e, w, h, 4, 2), (5, 0))            # 同じなら真ん中に近いほう
        self.assertEqual(R.best_window([0.0] * 20, w, h, 4, 2), (3, 0))       # 何もなければ真ん中
        self.assertEqual(R.best_window(e, w, h, 4, 2, must=(0, 0, 3, 2)), (0, 0))   # 選択範囲は必ず入れる
        with self.assertRaises(R.RecomposeError):
            R.best_window(e, w, h, 4, 2, must=(0, 0, 6, 2))
        with self.assertRaises(R.RecomposeError):
            R.best_window(e, w, h, 11, 2)
        with self.assertRaises(R.RecomposeError):
            R.energy([0], 2, 2)


    def test_to_full_keeps_center(self):
        # 6000×4000 の 1:1（4000×4000）は、1/15 に縮めると 400×266 の中の 267 幅。真ん中は元の大きさで 1000
        self.assertEqual(R.to_full(66, 400, 267, 6000, 4000, True), 1000)
        self.assertEqual(R.to_full(66, 400, 267, 6000, 4000, False), 992)     # 丸めた位置のまま（前のずれ 990 に近い）
        self.assertEqual(R.to_full(133, 400, 267, 6000, 4000, False), 2000)   # 右はし
        self.assertEqual(R.to_full(0, 400, 267, 6000, 4000, False), 0)
        self.assertEqual(R.to_full(5, 10, 10, 300, 300, False), 0)            # 枠が全部のとき
        self.assertEqual(R.to_full(27, 240, 135, 480, 270, False), 54)        # 3-34 の 1:1 と同じ
        e = [0.0, 1.0, 2.0, 0.0] * 2
        self.assertEqual(R.window_sum(e, 4, 2, 2, 2, 1, 0), 6.0)

if __name__ == "__main__":
    unittest.main()
