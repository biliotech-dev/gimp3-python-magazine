# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import cssgen as C  # noqa: E402


class TestCssGen(unittest.TestCase):
    def test_class_names(self):
        used = {}
        got = [C.class_name(n, used) for n in ("角丸長方形 1", "1番 ボタン", "見出し", "見出し", "a.b#c{d}", "", "--x", "-1a",
                                               "ロゴ\u202e", "  ", "価格（税込）", "a\u00d7b")]
        self.assertEqual(got, ["角丸長方形_1", "_1番_ボタン", "見出し", "見出し_2", "a_b_c_d_", "layer", "--x", "_-1a",
                               "ロゴ", "layer_2", "価格（税込）", "a_b"])
        for g in got:
            self.assertRegex(g, C.IDENT)
        self.assertEqual(len(C.class_name("あ" * 200, {})), C.MAX_CLASS)

    def test_comment_cannot_close(self):
        for t in ("見出し */ body { display: none } /*", "a*/*/b", "x\n*/y", "*" * 3 + "/"):
            c = C.comment(t)
            self.assertTrue(c.startswith("/* ") and c.endswith(" */"))
            self.assertEqual(c.count("*/"), 1, c)
            self.assertEqual(C.strip_comments(c), "")

    def test_font_family_quoted(self):
        self.assertEqual(C.font_family('Noto Sans CJK JP Bold'), '"Noto Sans CJK JP Bold", sans-serif')
        self.assertEqual(C.font_family('a"b\\c\n'), '"a\\"b\\\\c", sans-serif')

    def test_no_style_close_in_output(self):
        """HTML の <style> にはりつけても閉じないこと（K2）。コメントの「</」と、フォントの名前の「<」。"""
        self.assertEqual(C.comment("}</style><script>"), "/* }<\\/style><script> */")
        self.assertEqual(C.font_family("A</style>"), '"A\\3c /style>", sans-serif')
        bad = "}</style><script>alert(1)</script>"
        b = C.Box(bad, "text", 0, 0, 10, 10, color="#000000", font=bad, size_px=12)
        css, _names = C.stylesheet([C.Box(bad, "group", 0, 0, 20, 20, children=[b])], "x</style>.xcf")
        self.assertNotIn("</", css.lower())

    def test_group_children_relative(self):
        child = C.Box("ボタンの文字", "text", 120, 70, 80, 20, color="#FFFFFF", font="Sans-serif", size_px=16, justify="center")
        grp = C.Box("ボタン", "group", 100, 50, 200, 60, children=[child, C.Box("台", "fill", 100, 50, 200, 60, color="#E67E22")])
        css, names = C.stylesheet([grp], "banner.xcf")
        self.assertEqual(names, ["ボタン", "ボタンの文字", "台"])
        block = css.split(".ボタンの文字 {")[1].split("}")[0]
        self.assertIn("left: 20px;", block)
        self.assertIn("top: 20px;", block)
        self.assertIn("color: #ffffff;", block)
        self.assertIn("text-align: center;", block)
        self.assertIn("z-index: 2;", block)
        self.assertIn("background-color: #e67e22;", css)

    def test_values_are_ours(self):
        b = C.Box("x", "text", 0, 0, 10, 10, opacity=50, color="red; } body { x", font="F", size_px=12.5)
        css, _ = C.stylesheet([b], "a")
        self.assertNotIn("red;", css)
        self.assertIn("opacity: 0.5;", css)
        self.assertIn("font-size: 12.5px;", css)
        body = C.strip_comments(css)
        self.assertEqual(body.count("{"), 1)
        self.assertEqual(body.count("}"), 1)
        with self.assertRaises(ValueError):
            C.stylesheet([], "a")
        with self.assertRaises(ValueError):
            C.stylesheet([C.Box("x", "fill", 0, 0, 1, 1)] * (C.MAX_LAYERS + 1), "a")
        evil = C.Box("見出し */ body { display: none } /*", "fill", 0, 0, 10, 10, color="#000000")
        css, _ = C.stylesheet([evil], "a */ x { } /*")
        self.assertEqual(re.findall(r"[^\s{}]+\s*\{", C.strip_comments(css)), [".見出し_body_display_none_ {"])


if __name__ == "__main__":
    unittest.main()
