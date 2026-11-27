# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-63 印刷の細かい検査の部品のテスト（GIMP なしで動く）。AI は使わない
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import finecheck as F  # noqa: E402

PPI = 350.0
LIM = F.pt_to_px(0.3, PPI)


def canvas(w=200, h=120):
    return bytearray(w * h), w, h


class TestFineCheck(unittest.TestCase):
    def test_units(self):
        self.assertAlmostEqual(F.px_to_pt(24, PPI), 4.937, places=3)
        self.assertAlmostEqual(F.pt_to_px(6, PPI), 29.17, places=2)
        self.assertTrue(F.naive_px_ok(24))                                   # 画面の目安では「読める」
        self.assertAlmostEqual(F.px_to_mm(F.pt_to_px(0.3, PPI), PPI), 0.1058, places=4)

    def test_hairline_and_thick(self):
        ink, w, h = canvas()
        for x in range(10, 190):
            ink[20 * w + x] = int(255 * 0.4)                                # 0.4 画素ぶんの薄い線
            for y in range(60, 65):
                ink[y * w + x] = 255                                         # 5 画素の太い線
        r = F.thin_regions(ink, w, h, LIM)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0].box, (10, 20, 180, 1))
        self.assertAlmostEqual(r[0].thick_px, 0.4, places=2)
        self.assertEqual(F.thin_regions(F.naive_dark_only(ink), w, h, LIM), [])   # 濃い所だけだと見落とす

    def test_fringe_is_not_a_line(self):
        ink, w, h = canvas()
        for y in range(20, 40):
            ink[y * w + 50] = 20                                             # 太い縦の線のふちの、薄い 1 列
            for x in range(51, 56):
                ink[y * w + x] = 255
        self.assertEqual(F.thin_regions(ink, w, h, LIM), [])

    def test_diagonal(self):
        ink, w, h = canvas()
        for x in range(10, 190):
            ink[(20 + x * 3 // 10) * w + x] = 90                             # 斜めの細い線
        r = F.thin_regions(ink, w, h, LIM)
        self.assertEqual(len(r), 1)
        self.assertGreater(r[0].box[2], 150)

    def test_dot_and_transparent(self):
        ink, w, h = canvas()
        ink[50 * w + 50] = 255                                               # 1 点だけは線ではない
        self.assertEqual(F.thin_regions(ink, w, h, LIM), [])
        self.assertEqual(F.ink_bytes(bytes([0, 0, 0, 0, 0, 0, 0, 255, 255, 255, 255, 255])), bytearray([0, 255, 0]))

    def test_black_kind_and_text(self):
        self.assertEqual(F.black_kind((0.0, 0.01, 0.0, 1.0))[0], 1)
        n, kind = F.black_kind((0.72, 0.68, 0.67, 0.89))
        self.assertEqual(n, 4)
        self.assertIn("C 72%", kind)
        self.assertTrue(F.naive_is_k100((0, 0, 0)))
        texts = [F.TextInfo("注意", 24, (51, 51, 51), (0, 0, 10, 10)),
                 F.TextInfo("住所", 34, (0, 0, 0), (0, 0, 10, 10)),
                 F.TextInfo("名前", 88, (0, 0, 0), (0, 0, 10, 10)),
                 F.TextInfo("青", 44, (31, 95, 168), (0, 0, 10, 10))]
        rich = lambda rgb: (0.72, 0.68, 0.67, 0.89)                          # noqa: E731
        lines, marks = F.text_items(texts, PPI, 6.0, rich)
        self.assertEqual([l[0] for l in lines], ["×", "△", "○", "○"])
        self.assertEqual([t.name for t in marks], ["注意", "住所"])
        lines, marks = F.text_items(texts, PPI, 6.0, None)                  # プロファイルなしなら黒は決めない
        self.assertEqual([l[0] for l in lines], ["×", "○", "○", "○"])

    def test_limits(self):
        for bad in (lambda: F.check_range("x", 2.9, F.MIN_PT), lambda: F.check_range("x", 3.1, F.LINE_PT),
                    lambda: F.check_ppi(30), lambda: F.check_pixels(5000, 5000), lambda: F.check_pixels(0, 10)):
            with self.assertRaises(F.FineError):
                bad()
        self.assertEqual(F.check_ppi(350.0), 350.0)
        self.assertIn("見つかりませんでした", F.line_items([], PPI, 0.3)[0])
        self.assertTrue(F.profile_line(None).startswith("－"))

    def test_profile_file(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            real = d / "cmyk.icc"
            real.write_bytes(b"\x00" * 200)
            self.assertEqual(len(F.read_profile_bytes(real)), 200)
            link = d / "link.icc"
            link.symlink_to(real)
            with self.assertRaises(F.FineError) as cm:
                F.read_profile_bytes(link)
            self.assertIn("リンク", str(cm.exception))
            broken = d / "broken.icc"
            broken.symlink_to(d / "none.icc")
            with self.assertRaises(F.FineError):
                F.read_profile_bytes(broken)
            with self.assertRaises(F.FineError):                          # フォルダ
                F.read_profile_bytes(d)
            fifo = d / "pipe.icc"
            os.mkfifo(fifo)
            with self.assertRaises(F.FineError):                          # 名前つきパイプでも止まらずに断る
                F.read_profile_bytes(fifo)
            big = d / "big.icc"
            with open(big, "wb") as f:
                f.truncate(F.PROFILE_MAX + 1)
            with self.assertRaises(F.FineError):
                F.read_profile_bytes(big)
            empty = d / "empty.icc"
            empty.write_bytes(b"")
            with self.assertRaises(F.FineError):
                F.read_profile_bytes(empty)
            with self.assertRaises(F.FineError):
                F.read_profile_bytes(d / "none.icc")


if __name__ == "__main__":
    unittest.main()
