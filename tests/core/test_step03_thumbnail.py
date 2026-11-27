# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-51 YouTube のサムネイルの型（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import thumbnail as T
from gpm_core.text import TextError


def measure(s, size):
    return len(s) * size          # 全角 1 文字＝文字の大きさ、の見積もり


class Thumbnail(unittest.TestCase):
    def test_person_fits_by_height(self):
        W, H = T.size_of("4k")
        b = T.person_box(600, 900, W, H)
        self.assertLessEqual(b.h, H)
        self.assertEqual(b.y + b.h, H)
        self.assertLessEqual(b.x + b.w, W)
        n = T.naive_person_box(600, 900, W, H)
        self.assertGreater(n.h, H)                 # 失敗例ははみ出す

    def test_fit_size_inside_box(self):
        W, H = T.size_of("hd")
        box = T.text_box(W, H)
        lines = ["GIMPで", "サムネを作る"]
        s = T.fit_size(lines, box, measure)
        self.assertIsNotNone(s)
        self.assertTrue(T.fits(lines, s, box, measure))
        self.assertFalse(T.fits(lines, s + 1, box, measure))

    def test_outline_follows_size(self):
        self.assertEqual(T.outline_px(300), 30)
        self.assertEqual(T.outline_px(10), 2)
        self.assertLess(T.view_px(T.NAIVE_OUTLINE, 3840), 1.0)
        self.assertGreater(T.view_px(T.outline_px(300), 3840), 1.0)

    def test_cut_and_size_notes(self):
        with self.assertRaises(T.ThumbError):
            T.check_cut(bytes([255]) * 100)
        self.assertAlmostEqual(T.check_cut(bytes([0]) * 30 + bytes([255]) * 70), 0.3)
        self.assertIn("スマホからも", T.size_notes(1024 * 1024)[0])
        self.assertIn("2MB を超えて", T.size_notes(3 * 1024 * 1024)[0])
        self.assertIn("50MB も超えて", T.size_notes(51 * 1024 * 1024)[0])

    def test_inputs(self):
        self.assertEqual(T.check_title("一行目", ""), ["一行目"])
        with self.assertRaises(TextError):
            T.check_title("あ" * 15, "")
        with self.assertRaises(TextError):
            T.check_title("見えない\u202e文字", "")
        with self.assertRaises(T.ThumbError):
            T.size_of("8k")
        head = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + (600).to_bytes(4, "big") + (900).to_bytes(4, "big")
        self.assertEqual(T.png_size(head), (600, 900))
        with self.assertRaises(T.ThumbError):
            T.png_size(b"\xff\xd8\xff\xe0" + b"0" * 20)
        with self.assertRaises(T.ThumbError):
            T.plan(1280, 720, ["あ"], None, T.Box(0, 0, 1, 1), "#ffffff", "#000000")
        p = T.plan(1280, 720, ["あ"], 100, T.Box(0, 0, 1, 1), "#ffffff", "#f0f0f0")
        self.assertIn("近すぎます", p[-1])


if __name__ == "__main__":
    unittest.main()
