# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-13 レイヤースタイルのプリセット（core.layerstyle）の単体テスト。GIMP なしで動く。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import layerstyle as L


def preset(**effects):
    return {"format": "gpm-style", "version": 1, "name": "t", "effects": effects}


class Order(unittest.TestCase):
    def test_bevel_stroke_glow_shadow(self):
        p = preset(shadow={"x": 3, "y": 3, "blur": 2, "opacity": 0.5, "color": "#000000"},
                   stroke={"width": 2, "opacity": 1, "color": "#FFFFFF"},
                   bevel={"radius": 3, "depth": 40, "elevation": 25, "azimuth": 68},
                   glow={"size": 2, "blur": 5, "opacity": 0.8, "color": "#ffcc00"})
        steps = L.plan(p)
        self.assertEqual([s[0] for s in steps], [L.filter_name(k) for k in ("bevel", "stroke", "glow", "shadow")])
        self.assertEqual(steps[1][2]["color"], "#ffffff")
        self.assertEqual(steps[1][2]["grow-radius"], 2.0)
        self.assertEqual(steps[3][2]["grow-radius"], 0.0)

    def test_builtins_are_valid(self):
        for p in L.BUILTIN.values():
            self.assertEqual(L.check(p)["effects"], p["effects"])


class Limits(unittest.TestCase):
    def test_too_far_shadow_is_refused(self):
        with self.assertRaisesRegex(L.StyleError, r"shadow.x が範囲の外です（3000。-40〜40）"):
            L.check(preset(shadow={"x": 3000, "y": 3000, "blur": 0, "opacity": 0.5, "color": "#000000"}))

    def test_bad_values(self):
        ok = {"width": 2, "opacity": 1, "color": "#ffffff"}
        for bad, msg in (({**ok, "width": True}, "数で"), ({**ok, "color": "white"}, "#rrggbb"),
                         ({**ok, "extra": 1}, "知らない項目"), ({"width": 2, "opacity": 1}, "足りない項目")):
            with self.assertRaisesRegex(L.StyleError, msg):
                L.check(preset(stroke=bad))
        with self.assertRaisesRegex(L.StyleError, "知らない効果"):
            L.check(preset(emboss={}))
        with self.assertRaisesRegex(L.StyleError, "整数"):
            L.check(preset(bevel={"radius": 3, "depth": 4.5, "elevation": 25, "azimuth": 68}))

    def test_json_traps(self):
        good = L.dump(L.BUILTIN["headline"])
        self.assertEqual(L.load_text(good)["name"], "見出し（白フチ＋影）")
        for text, msg in (('{"a": NaN}', "NaN"), ('{"format": 1, "format": 2}', "2 回"),
                          ("[" * 5000 + "]" * 5000, "大きすぎ|深すぎ|形が違います"), ("x" * 20000, "大きすぎ"), ("{", "書き方")):
            with self.assertRaisesRegex(L.StyleError, msg):
                L.load_text(text)

    def test_huge_integers(self):
        base = '{"format": "gpm-style", "version": 1, "name": "x", "effects": {"shadow": {"x": %s, "y": 0, "blur": 0, "opacity": 1, "color": "#000000"}}}'
        for digits, msg in ((401, "長すぎます"), (350, "範囲の外"), (5000, "長すぎます")):
            with self.assertRaisesRegex(L.StyleError, msg):
                L.load_text(base % ("9" * digits))

    def test_bevel_radius_up_to_8(self):
        ok = {"radius": 8, "depth": 40, "elevation": 25, "azimuth": 68}
        L.check(preset(bevel=ok))
        with self.assertRaisesRegex(L.StyleError, r"bevel.radius が範囲の外です（12。1〜8）"):
            L.check(preset(bevel=dict(ok, radius=12)))

    def test_gegl_keys_cover_fields(self):
        for kind, (op, keys) in L.GEGL_KEYS.items():
            self.assertEqual(set(keys), set(L.FIELDS[kind]), kind)

    def test_file_name(self):
        self.assertEqual(L.file_name("../../見出し ok"), "ok.gpm-style.json")


class RoundTrip(unittest.TestCase):
    def test_from_filters(self):
        steps = L.plan(L.BUILTIN["button"])
        back = L.from_filters("ボタン", [(n, p) for n, _op, p in steps] + [("ほかのフィルター", {})])
        self.assertEqual(back["effects"], L.BUILTIN["button"]["effects"])
        with self.assertRaisesRegex(L.StyleError, "スタイルがありません"):
            L.from_filters("x", [("ほかのフィルター", {})])

    def test_color(self):
        for h in ("#000000", "#ffffff", "#336699", "#ffd23f"):
            self.assertEqual(L.linear_to_hex(L.hex_to_linear(h)), h)

    def test_reach(self):
        self.assertEqual(L.reach(L.BUILTIN["headline"]), 4 + 6 + 9)


if __name__ == "__main__":
    unittest.main()
