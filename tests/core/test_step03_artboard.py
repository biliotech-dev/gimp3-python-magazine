# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-15 アートボード（core.artboard）の単体テスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import artboard as A


class Boards(unittest.TestCase):
    def test_make_board(self):
        b = A.make_board("投稿", (0, 0, 1080, 1080))
        self.assertEqual(b, A.Board("投稿", 0, 0, 1080, 1080))
        with self.assertRaisesRegex(A.BoardError, "台紙がありません"):
            A.make_board("空", None)
        with self.assertRaisesRegex(A.BoardError, "大きすぎます"):
            A.make_board("長い", (0, 0, 13000, 10))
        with self.assertRaisesRegex(A.BoardError, "大きすぎます"):
            A.make_board("広い", (0, 0, 8000, 8000))

    def test_count(self):
        with self.assertRaisesRegex(A.BoardError, "ありません"):
            A.check_count(0)
        A.check_count(A.MAX_BOARDS)
        with self.assertRaisesRegex(A.BoardError, "50 枚まで"):
            A.check_count(A.MAX_BOARDS + 1)

    def test_file_stem(self):
        self.assertEqual(A.file_stem("Instagram 投稿"), "Instagram 投稿")
        for bad in ("../ポスター", "SNS/横長", "..\\..\\x", "/etc/passwd", "..", "CON"):
            stem = A.file_stem(bad)
            self.assertNotIn("/", stem)
            self.assertNotIn("\\", stem)
            self.assertNotIn("..", stem)
            self.assertTrue(stem, bad)
        self.assertEqual(A.file_stem("../ポスター"), "__ポスター")
        for bad in ("\u202ekcod.png", "a\u200bb", "a\u2066b\u2069", "bell\u0007", "a\u0085b"):
            stem = A.file_stem(bad)
            self.assertFalse(any(ch in stem for ch in "\u202e\u200b\u2066\u2069\u0007\u0085"), repr(stem))
        self.assertEqual(A.file_stem("\u202ekcod.png"), "_kcod.png")
        self.assertEqual(len(A.file_stem("あ" * 500)), 120)

    def test_layout(self):
        a = A.Board("a", 0, 0, 1080, 1080)
        b = A.Board("b", 1180, 0, 1200, 675)
        self.assertEqual(A.next_slot([]), (0, 0))
        self.assertEqual(A.next_slot([a, b]), (2480, 0))
        self.assertEqual(A.canvas_for([a, b]), (0, 0, 2380, 1080))
        self.assertEqual(A.overlaps([a, b]), [])
        self.assertEqual(A.overlaps([a, A.Board("c", 1000, 0, 100, 100)]), [("a", "c")])


if __name__ == "__main__":
    unittest.main()
