# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-47 手順書（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import manual as M  # noqa: E402


class TestManual(unittest.TestCase):
    def test_parse(self):
        st = M.parse_steps("# コメント\n2.png | 「ファイル」を開く\n\n10.png@120,80 | 保存する\r\n")
        self.assertEqual([(s.name, s.desc, s.pos) for s in st],
                         [("2.png", "「ファイル」を開く", None), ("10.png", "保存する", (120, 80))])
        for bad in ("", "# だけ", "a.png 説明", "../a.png | x", ".a.png | x", "a.gif | x", "a.png | x\u202e",
                    "a.png | " + "あ" * 201, "\n".join(f"{i}.png | x" for i in range(51)), "a.png@1 | x"):
            with self.assertRaises(M.ManualError, msg=repr(bad)):
                M.parse_steps(bad)

    def test_sizes(self):
        self.assertEqual(M.fit(2560, 1600, 1200), (1200, 750))
        self.assertEqual(M.fit(800, 500, 1200), (800, 500))
        self.assertEqual(M.badge_size(1200, 750), 60)
        self.assertEqual(M.badge_size(300, 200), 28)
        s = M.Step("a.png", "x", (2500, 10))
        self.assertEqual(M.badge_center(s, 2560, 1600, 1200, 750, 60), (1170, 30))
        self.assertEqual(M.badge_center(M.Step("a.png", "x"), 2560, 1600, 1200, 750, 60), (45, 45))
        with self.assertRaises(M.ManualError):
            M.badge_center(M.Step("a.png", "x", (2560, 0)), 2560, 1600, 1200, 750, 60)
        for sw, sh in ((553, 1200), (1200, 750), (400, 3000), (3000, 400), (1080, 1054)):
            bx, by, bw, bh = M.desc_box(sw, sh)
            self.assertLessEqual(by + bh, M.PAGE[1] - M.MARGIN, (sw, sh))
        self.assertEqual(M.page_layout(553, 1200), (377, 220, 486, 1054))
        x, y, w, h = M.page_layout(1200, 750)
        self.assertEqual((x, y, w, h), (80, 220, 1080, 675))

    def test_markdown(self):
        st = [M.Step("a.png", "<img src=x onerror=alert(1)> と [ここ](javascript:alert(1)) を押す")]
        md = M.render_markdown("手順 #1", st, ["step-01.png"])
        self.assertIn("&lt;img src=x onerror=alert\\(1\\)&gt;", md)
        self.assertIn("\\[ここ\\]\\(javascript:alert\\(1\\)\\)", md)
        self.assertIn("![手順 1](step-01.png)", md)
        self.assertTrue(md.startswith("# 手順 \\#1\n"))
        self.assertIn("<img src=x", M.md_naive("t", st, ["step-01.png"]))
        with self.assertRaises(M.ManualError):
            M.render_markdown("t", st, ["../x.png"])
        self.assertEqual(M.check_title("使い方"), "使い方")
        for bad in ("", " 使い方", "a\u202e"):
            with self.assertRaises(M.ManualError):
                M.check_title(bad)


if __name__ == "__main__":
    unittest.main()
