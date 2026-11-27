# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-39 ブランドキット（GIMP なし）。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import brandkit as B  # noqa: E402

KIT = {"format": "gpm-brandkit/1", "name": "ひかり塾", "colors": [{"name": "藍", "hex": "#1F3A5F"}, {"name": "白", "hex": "#FFFFFF"}],
       "fonts": ["Sans-serif"], "logos": ["logo.png"]}


class TestBrandKit(unittest.TestCase):
    def test_load(self):
        k = B.load_text(json.dumps(KIT))
        self.assertEqual(k["tolerance"], 3.0)
        self.assertEqual(k["colors"][0]["hex"], "#1F3A5F")
        bad = [
            '{"format": "gpm-brandkit/1", "name": "a", "name": "b", "colors": []}',      # 2 回書き
            json.dumps(dict(KIT, format="other")),
            json.dumps(dict(KIT, extra=1)),                                              # 知らない項目
            json.dumps(dict(KIT, colors=[])),
            json.dumps(dict(KIT, colors=[{"name": "藍", "hex": "#1F3A5"}])),
            json.dumps(dict(KIT, colors=[{"name": "藍", "hex": "#000000"}, {"name": "藍", "hex": "#111111"}])),
            json.dumps(dict(KIT, colors=[{"name": "c%d" % i, "hex": "#000000"} for i in range(33)])),
            json.dumps(dict(KIT, name="a\u202eb")),                                       # 向きを変える文字
            json.dumps(dict(KIT, name="../x")),
            json.dumps(dict(KIT, fonts=['Sans" font="x'])),
            json.dumps(dict(KIT, logos=["../logo.png"])),
            json.dumps(dict(KIT, logos=[".hidden"])),
            json.dumps(dict(KIT, tolerance=100)),
            json.dumps(dict(KIT, tolerance=True)),
            '{"format": "gpm-brandkit/1", "name": "a", "colors": [{"name": "x", "hex": "#000000"}], "tolerance": NaN}',
            "x" * (B.MAX_BYTES + 1),
            "[1, 2]",
        ]
        for t in bad:
            with self.assertRaises(B.KitError, msg=t[:60]):
                B.load_text(t)

    def test_read_kit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "brand.json"
            p.write_text(json.dumps(KIT), encoding="utf-8")
            self.assertEqual(B.read_kit(p)["name"], "ひかり塾")
            os.symlink(p, Path(d) / "link.json")
            with self.assertRaises(B.KitError):
                B.read_kit(Path(d) / "link.json")
            os.mkfifo(Path(d) / "pipe.json")
            with self.assertRaises(B.KitError):
                B.read_kit(Path(d) / "pipe.json")
            (Path(d) / "sjis.json").write_bytes(json.dumps(KIT, ensure_ascii=False).encode("cp932"))
            with self.assertRaises(B.KitError):
                B.read_kit(Path(d) / "sjis.json")

    def test_color_font_logo(self):
        k = B.load_text(json.dumps(KIT))
        self.assertEqual(B.judge_color("文字の色", (31, 58, 95), k), (None, "藍"))
        self.assertEqual(B.judge_color("文字の色", (32, 59, 96), k)[1], "藍")          # ΔE 1 未満
        msg, _ = B.judge_color("文字の色", (255, 0, 0), k)
        self.assertIn("#FF0000", msg)
        self.assertTrue(B.font_ok("Sans-serif Bold Italic", k))
        self.assertFalse(B.font_ok("Sans-serif Mono", k))
        self.assertFalse(B.font_ok("Serif", k))
        self.assertIsNone(B.judge_font("書体", "Sans-serif", k))
        self.assertEqual(B.markup_colors('<span foreground="#00ff00">a</span><span color=\'#123456\'>b</span>'), ["#00FF00", "#123456"])
        for v, want in (("#0f0", "#00FF00"), ("#0f08", "#00FF00"), ("#00ff0080", "#00FF00"), ("#000fff000", "#00FF00"),
                        ("#0000ffff0000", "#00FF00"), ("#abcdef", "#ABCDEF"), ("#12345", None), ("green", None), ("", None)):
            self.assertEqual(B.parse_hex(v), want, v)
        r = B.read_markup_colors('<span foreground="#f00">a</span><span fgcolor="green">b</span>'
                                 '<span color="#ff000080">c</span><span background="#ffff00">d</span>')
        self.assertEqual(r, {"colors": ["#FF0000"], "unread": ["green"], "background": ["#ffff00"], "lines": []})
        r = B.read_markup_colors('<span underline="single" underline_color="#00ff00" strikethrough_color="red">a</span>'
                                 '<span font="Sans color=\'#0000ff\'">b</span>')
        self.assertEqual((r["colors"], r["unread"], r["lines"]),
                         ([], [], ["underline_color=#00ff00", "strikethrough_color=red"]))     # 値の中の color= は拾わない
        with self.assertRaises(B.KitError) as cm:
            B.load_text("\ufeff" + json.dumps(KIT))
        self.assertIn("BOM", str(cm.exception))
        with self.assertRaises(B.KitError) as cm:
            B.load_text(json.dumps(dict(KIT)).replace('"colors"', '"tolerance": ' + "9" * 5000 + ', "colors"'))
        self.assertIn("長すぎる数", str(cm.exception))
        with self.assertRaises(B.KitError):
            B.load_text(json.dumps(dict(KIT, logos=["C:x.png"])))
        fk = {"fonts": ["Sans-serif", "Noto Sans CJK JP"]}
        for f in ("Sans-serif DemiBold", "Sans-serif Ultra-Bold", "Noto Sans CJK JP W3", "Sans-serif Bold Italic"):
            self.assertTrue(B.font_ok(f, fk), f)
        for f in ("sans-serif", "Sans-serif W10", "Sans-serif Mono", "Sans-serif bold"):
            self.assertFalse(B.font_ok(f, fk), f)
        names = {"green": "#008000"}
        r = B.read_markup_colors('<span fgcolor="green">b</span>', names.get)
        self.assertEqual((r["colors"], r["unread"]), (["#008000"], []))
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "logo.png").write_bytes(b"x")
            (Path(d) / "old.png").write_bytes(b"x")
            self.assertIsNone(B.judge_logo(str(Path(d) / "logo.png"), d, k))
            self.assertIn("old.png", B.judge_logo(str(Path(d) / "old.png"), d, k))
            self.assertIn("リンクレイヤーではありません", B.judge_logo(None, d, k))
            os.symlink(Path(d) / "old.png", Path(d) / "sub_link.png")
            self.assertIsNotNone(B.judge_logo(str(Path(d) / "sub_link.png"), d, k))   # 名前だけ同じでも、本当の場所でくらべる
        self.assertTrue(B.is_logo_name("会社のロゴ（上）", k))
        self.assertTrue(B.is_logo_name("Logo top", k))
        self.assertEqual(B.unused(k, ["藍"], ["Sans-serif Bold"]), ["この画像で使っていないキットの色：白"])
        self.assertEqual(B.palette_name(k), "GPM ブランド：ひかり塾")


if __name__ == "__main__":
    unittest.main()
