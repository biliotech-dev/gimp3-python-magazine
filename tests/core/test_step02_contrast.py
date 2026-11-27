# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-19（コントラスト比）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import contrast  # noqa: E402
from gpm_core.contrast import ContrastError  # noqa: E402

W, K = (255, 255, 255), (0, 0, 0)


class TestContrast(unittest.TestCase):
    def test_luminance_and_ratio(self):
        self.assertEqual(contrast.luminance(W), 1.0)
        self.assertEqual(contrast.luminance(K), 0.0)
        self.assertAlmostEqual(contrast.ratio(W, K), 21.0)
        self.assertAlmostEqual(contrast.ratio(K, W), 21.0)          # 順番によらない
        self.assertAlmostEqual(contrast.ratio(W, W), 1.0)
        self.assertAlmostEqual(contrast.ratio((0x76, 0x76, 0x76), W), 4.5422, places=3)
        self.assertAlmostEqual(contrast.ratio((0x77, 0x77, 0x77), W), 4.4781, places=3)
        # しきい値 0.04045 の近く（10/255 = 0.0392 は直線の側、11/255 = 0.0431 は曲線の側）
        self.assertAlmostEqual(contrast._lin(10), 10 / 255 / 12.92)
        self.assertAlmostEqual(contrast._lin(11), ((11 / 255 + 0.055) / 1.055) ** 2.4)

    def test_shown_truncates(self):
        self.assertEqual(contrast.shown(4.4999), "4.49")
        self.assertEqual(contrast.shown(4.478), "4.47")
        self.assertEqual(contrast.shown(4.5), "4.50")
        self.assertEqual(contrast.shown(21.0), "21.00")

    def test_size(self):
        self.assertEqual(contrast.css_px(30, 1080), 30)
        self.assertAlmostEqual(contrast.css_px(30, 1080, 375), 10.4166, places=3)
        with self.assertRaises(ContrastError):
            contrast.css_px(30, 1080, -1)
        self.assertTrue(contrast.is_large(24, False))
        self.assertFalse(contrast.is_large(23.9, False))
        self.assertTrue(contrast.is_large(18.67, True))
        self.assertFalse(contrast.is_large(18.6, True))
        self.assertTrue(contrast.is_bold("Sans-serif Bold"))
        self.assertTrue(contrast.is_bold("Noto Sans CJK JP Black"))
        self.assertFalse(contrast.is_bold("Sans-serif"))
        self.assertEqual(contrast.need("AA", False), 4.5)
        self.assertEqual(contrast.need("AAA", True), 4.5)
        with self.assertRaises(ContrastError):
            contrast.need("A", False)

    def test_worst(self):
        bg = [W] * 99 + [K]
        self.assertEqual(contrast.worst(K, bg)[1], 1.0)              # いちばん悪い 1 画素
        self.assertAlmostEqual(contrast.worst(K, bg)[0], 21.0)       # 悪いほうの 1%（1 画素）は数えない
        bg = [W] * 198 + [K] * 2
        self.assertAlmostEqual(contrast.worst(K, bg)[0], 21.0)       # 200 画素なら 2 画素まで数えない
        bg = [W] * 197 + [K] * 3
        self.assertAlmostEqual(contrast.worst(K, bg)[0], 1.0)        # 3 画素あれば、黒が残る
        with self.assertRaises(ContrastError):
            contrast.worst(K, [])
        self.assertEqual(contrast.worst(K, {W: 198, K: 2}), (21.0, 1.0))  # 色ごとの数でも同じ
        self.assertEqual(contrast.mean_color({W: 1, K: 1}), (128, 128, 128))

    def test_judge_uses_worst(self):
        # F83：判定はいちばん悪い値。1% を除いた値は参考
        r = contrast.judge("w", K, {W: 198, K: 2}, 20, False)
        self.assertEqual(r.r, 1.0)
        self.assertEqual(r.r_ex, 21.0)
        self.assertFalse(r.ok)
        self.assertIn("1.00:1", contrast.line(r))
        self.assertIn("（参考：悪いほうの 1% を除くと 21.00:1）", contrast.line(r))
        self.assertNotIn("参考", contrast.line(contrast.judge("u", K, [W], 20, False)))   # 一色なら出さない
        self.assertEqual(contrast.mean_color([W, K]), (128, 128, 128))

    def test_judge_and_lines(self):
        r = contrast.judge("a", (0x77, 0x77, 0x77), [W], 20, False)
        self.assertFalse(r.ok)
        self.assertIn("× 不足", contrast.line(r))
        self.assertIn("4.47:1", contrast.line(r))
        r = contrast.judge("b", (0x94, 0x94, 0x94), [W], 20, True)
        self.assertTrue(r.ok and r.large)
        r = contrast.judge("c", K, [W], 40, False, note=contrast.layer_note(60, True))
        self.assertFalse(r.ok)
        self.assertIn("△ 要確認", contrast.line(r))
        self.assertEqual(contrast.layer_note(100, True), "")
        self.assertIn("ノーマルでない", contrast.layer_note(100, False))
        grad = [(v, v, v) for v in range(0, 256)]
        r = contrast.judge("g", W, grad[:200], 64, False)
        self.assertEqual(len(contrast.notes([r])), 1 if r.r_mean >= r.need > r.r else 0)
        self.assertIn("合格 1・不足 1・要確認 1", contrast.summary([
            contrast.judge("x", K, [W], 20, False), contrast.judge("y", W, [W], 20, False),
            contrast.judge("z", K, [W], 20, False, note="n")]))

    def test_csv_and_misc(self):
        rows = contrast.csv_rows([contrast.judge("=x", K, [W], 20, False)], "AA")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "=x")                           # 無効にするのは report.write_report
        self.assertEqual(rows[1][9], "合格")
        self.assertEqual(rows[0][2], "比（いちばん悪い・判定）")
        self.assertEqual(contrast.check_color("#0a0B0c", "色"), (10, 11, 12))
        with self.assertRaises(ContrastError):
            contrast.check_color("black", "色")
        self.assertEqual(contrast.hex_of((10, 11, 12)), "#0A0B0C")
        self.assertEqual(contrast.name_of("  a\\n b  "), "a\\n b")
        self.assertEqual(contrast.name_of("x" * 30), "x" * 20 + "…")


if __name__ == "__main__":
    unittest.main()
