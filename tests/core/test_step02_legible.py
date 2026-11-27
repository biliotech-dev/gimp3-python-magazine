# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-21（小さすぎる文字・細すぎる線の警告）の計算のテスト。GIMP なしで動く。"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import legible  # noqa: E402
from gpm_core.legible import LegibleError  # noqa: E402


def band(w, h, rows):
    a = bytearray(w * h)
    for y in rows:
        for x in range(w):
            a[y * w + x] = 255
    return bytes(a)


class Scale(unittest.TestCase):
    def test_scale(self):
        self.assertAlmostEqual(legible.scale(1080, 375), 375 / 1080)
        self.assertEqual(legible.scale(1080, 0), 1.0)

    def test_bad(self):
        for args in ((0, 375), (1080, -1), (1080, 20001)):
            with self.assertRaises(LegibleError):
                legible.scale(*args)

    def test_need(self):
        self.assertEqual(legible.need_image_px(1080, 375), 32)     # 11 ÷ 0.347 = 31.68
        self.assertEqual(legible.need_image_px(375, 375), 11)      # ちょうどのとき、12 にしない
        self.assertEqual(legible.need_image_px(800, 0), 11)


class Widths(unittest.TestCase):
    def test_runs(self):
        self.assertEqual(legible._runs_1d([0, 1, 1, 0, 1]), [0, 2, 2, 0, 1])

    def test_horizontal_band(self):
        ws = legible.widths(band(50, 10, (4, 5, 6)), 50, 10)
        self.assertEqual(len(ws), 150)
        self.assertEqual(legible.median(ws), 3)

    def test_vertical_band(self):
        w, h = 10, 50
        a = bytearray(w * h)
        for y in range(h):
            a[y * w + 3] = a[y * w + 4] = 255
        self.assertEqual(legible.median(legible.widths(bytes(a), w, h)), 2)

    def test_diagonal_counts_shorter(self):
        """45 度の線：横と縦だけでは 3、斜めも数えると 2√2（どちらも本当の太さより太い）。"""
        w = h = 60
        a = bytearray(w * h)
        for y in range(h):
            for x in range(w):
                if abs(x - y) <= 1:
                    a[y * w + x] = 255
        hv = legible.median(legible.widths(bytes(a), w, h, diagonal=False))
        dg = legible.median(legible.widths(bytes(a), w, h))
        self.assertEqual(hv, 3)
        self.assertAlmostEqual(dg, 2 * math.sqrt(2))
        self.assertLess(dg, hv)

    def test_alpha_threshold(self):
        a = bytes([127, 128, 255, 0])
        self.assertEqual(len(legible.widths(a, 4, 1)), 2)   # 128 以上の 2 つだけ数える

    def test_limits(self):
        with self.assertRaises(LegibleError):
            legible.widths(b"", 3000, 3000)
        with self.assertRaises(LegibleError):
            legible.widths(b"\xff" * 3, 2, 2)

    def test_empty(self):
        self.assertEqual(legible.widths(bytes(4), 2, 2), [])
        with self.assertRaises(LegibleError):
            legible.median([])


class Judge(unittest.TestCase):
    def test_small_text(self):
        r = legible.judge("Weekdays", "文字", 375 / 1080, 24.0, [2.0] * 10)
        self.assertTrue(r.small and r.thin_bad and not r.ok)
        self.assertIn("× 注意", legible.line(r))
        self.assertIn("文字 8.3px（11px 未満）", legible.line(r))

    def test_boundary(self):
        r = legible.judge("a", "文字", 1.0, 11.0, [1.0])
        self.assertFalse(r.small or r.thin_bad)                       # ちょうど 11px・1px は大丈夫
        self.assertTrue(legible.judge("a", "文字", 1.0, 10.99, [1.0]).small)
        self.assertTrue(legible.judge("a", "絵", 1.0, None, [0.99]).thin_bad)

    def test_thin_by_median_not_share(self):
        """1px 未満の画素が 37% あっても、真ん中の値が 1px 以上なら大丈夫（割合は参考）。"""
        ws = [0.9] * 37 + [1.1] * 63
        r = legible.judge("Regular", "文字", 1.0, 14.0, ws)
        self.assertTrue(r.ok)
        self.assertIn("1px 未満 37%", legible.line(r))

    def test_note_is_hold(self):
        r = legible.judge("big", "絵", 1.0, None, None, "大きすぎるので、線の太さは調べていません")
        self.assertFalse(r.ok)
        self.assertTrue(legible.line(r).startswith("△ 要確認"))

    def test_summary(self):
        rs = [legible.judge("a", "文字", 1.0, 8.0, None), legible.judge("b", "絵", 1.0, None, [3.0]),
              legible.judge("c", "絵", 1.0, None, None, "大きすぎる")]
        self.assertIn("レイヤー 3 枚（注意 1・要確認 1）", legible.summary(rs, 375))
        self.assertIn("幅 375px で表示", legible.summary(rs, 375))
        self.assertIn("等倍で表示", legible.summary(rs, 0))

    def test_name(self):
        self.assertEqual(legible.name_of("a\nb  c"), "a b c")
        self.assertEqual(legible.name_of("x" * 25), "x" * 20 + "…")

    def test_disclaimer(self):
        self.assertIn("目安です", legible.DISCLAIMER)
        self.assertIn("実際の大きさで見て", legible.DISCLAIMER)


if __name__ == "__main__":
    unittest.main()
