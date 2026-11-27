# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-41 デザイントークン（GIMP なし）。"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import tokens as T  # noqa: E402

LINE = re.compile(r"^(/\* GIMP の gpm-tokens で書き出したデザイントークン \*/|:root \{|@theme \{|\}|  --[a-z0-9-]+: (#[0-9a-f]{6}|[0-9.]+px);)$")


class TestTokens(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(T.slug("Brand Blue"), "brand-blue")
        self.assertEqual(T.slug("見出し [h1]"), "h1")
        self.assertEqual(T.slug("見出し"), "")
        self.assertEqual(T.slug("ＡＢＣ　１"), "abc-1")           # 全角は半角にしてから
        self.assertEqual(T.slug("a" * 100), "a" * 40)
        self.assertEqual(T.slug("x; } body { background: url(//e) }"), "x-body-background-url-e")

    def test_build_and_names(self):
        tk, notes = T.build([("藍", "#1F3A5F"), ("白", "#ffffff"), ("藍", "#1f3a5f"), ("bad", "red"), ("bad2", "#12345")],
                            [("見出し [h1]", 28), ("本文", 16), ("本文", 16), ("注", 12.5), ("本文", 18),
                             ("big", 5000), ("zero", 0.5), ("nan", float("nan")), ("inf", float("inf")), ("t", True)])
        self.assertEqual([(t.kind, t.name, t.value) for t in tk],
                         [("color", "1", "#1f3a5f"), ("color", "2", "#ffffff"), ("size", "h1", 28.0), ("size", "1", 16.0),
                          ("size", "2", 12.5), ("size", "3", 18.0)])
        self.assertEqual(len(notes), 7)
        tk, _ = T.build([("main", "#000000"), ("main", "#111111")], [])
        self.assertEqual([t.name for t in tk], ["main", "main-2"])
        with self.assertRaises(T.TokenError):
            T.build([("c", "#000000")] * 201, [])

    def test_render_safe(self):
        evil = ["x; } body { background: url(https://example.invalid/a) } :root {", "*/ @import url(x); /*", "a\nb",
                "</style><script>alert(1)</script>", "\u202eevil", "{color.a}", "$type", "..\\..\\x"]
        tk, _ = T.build([(e, "#123456") for e in evil], [(e, 20) for e in evil])
        for fmt in ("css", "tailwind"):
            css = T.render(tk, fmt)
            for line in css.rstrip("\n").split("\n"):
                self.assertRegex(line, LINE)
        data = json.loads(T.render(tk, "json"))
        for group in data.values():
            for name in group:
                self.assertRegex(name, r"^[a-z0-9-]+$")
        self.assertNotIn("<", T.render(tk, "json"))
        self.assertIn("@theme {", T.render(tk, "tailwind"))
        self.assertIn("--text-", T.render(tk, "tailwind"))
        with self.assertRaises(T.TokenError):
            T.render([], "css")
        with self.assertRaises(T.TokenError):
            T.render(tk, "js")

    def test_json_format(self):
        tk, _ = T.build([("Brand", "#f2a900")], [("Body", 16), ("Note", 12.5)])
        d = json.loads(T.render(tk, "json"))
        self.assertEqual(d["color"]["brand"], {"$type": "color", "$value": {"colorSpace": "srgb", "components": [0.949, 0.6627, 0.0], "hex": "#f2a900"}})
        self.assertEqual(d["font-size"]["body"]["$value"], {"value": 16, "unit": "px"})
        self.assertEqual(d["font-size"]["note"]["$value"], {"value": 12.5, "unit": "px"})

    def test_file_name(self):
        self.assertEqual(T.file_name("banner", "json"), "banner.tokens.json")
        bad = T.file_name("../../etc/passwd", "css")
        self.assertTrue("/" not in bad and "\\" not in bad and not bad.startswith(".") and bad.endswith(".tokens.css"), bad)
        self.assertEqual(T.file_name("", "tailwind"), "design.theme.css")

    def test_write_new(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a = T.write_new(d, "banner", "json", "x")
            b = T.write_new(d, "banner", "json", "y")
            self.assertEqual((a.name, b.name), ("banner.tokens.json", "banner-2.tokens.json"))
            self.assertEqual((a.read_text(), b.read_text()), ("x", "y"))
            os.symlink(Path(d) / "nowhere", Path(d) / "banner-3.tokens.json")
            self.assertEqual(T.write_new(d, "banner", "json", "z").name, "banner-4.tokens.json")   # リンクの名前も使わない
            self.assertFalse((Path(d) / "nowhere").exists())                                    # リンクの先も作らない
            self.assertEqual(T.write_new(d, "../up", "css", "z").parent, Path(d).resolve())

    def test_write_new_swap(self):
        """作ったあと・書く前に、その名前をリンクに入れかえられても、リンクの先には書かない（開き直さない）。"""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            victim = Path(d) / "victim.txt"
            victim.write_text("大事")

            def swap(target):
                os.unlink(target)
                os.symlink(victim, target)
            with self.assertRaises(T.TokenError) as cm:
                T.write_new(d, "banner", "css", ":root {}\n", _between=swap)
            self.assertIn("入れかわりました", str(cm.exception))
            self.assertEqual(victim.read_text(), "大事")
            self.assertTrue((Path(d) / "banner.tokens.css").is_symlink())      # 入れかえられたリンクは消さない

    def test_long_name(self):
        import tempfile
        stem = "あ" * 90
        self.assertEqual(len(T.file_name(stem, "css", 2)) - len(".tokens.css"), 80)
        self.assertTrue(T.file_name(stem, "css", 2).endswith("-2.tokens.css"))
        with tempfile.TemporaryDirectory() as d:
            a = T.write_new(d, stem, "css", "x")
            b = T.write_new(d, stem, "css", "y")
            self.assertNotEqual(a.name, b.name)
            self.assertTrue(b.name.endswith("-2.tokens.css"))

    def test_listing_json_group(self):
        tk, _ = T.build([("Brand", "#f2a900")], [("見出し [h1]", 28)])
        js = T.listing(tk, "json")
        self.assertTrue(any("font-size.h1 = 28px" in t for t in js), js)
        self.assertIn("h1", json.loads(T.render(tk, "json"))["font-size"])

    def test_markup_sizes(self):
        self.assertEqual(T.markup_sizes(None), [])
        self.assertEqual(T.markup_sizes('<markup>本文 <span foreground="#ff0000">赤</span></markup>'), [])
        self.assertEqual(T.markup_sizes('<markup><span size="61440">大</span>小</markup>'), ['size="61440"'])
        self.assertEqual(T.markup_sizes("<span font='Sans Bold 30'>a</span><big>b</big>"), ["font=\"Sans Bold 30\"", "<big>"])
        self.assertEqual(T.markup_sizes('<span font="Sans Bold">a</span>'), [])     # 数のない書体の指定は大きさではない
        self.assertEqual(T.markup_sizes('H<sub>2</sub>O x<SUP>2</SUP>'), ["<sub>", "<sup>"])   # 下付き・上付きも小さくなる


if __name__ == "__main__":
    unittest.main()
