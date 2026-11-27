# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-28（フィルターを選ぶと Python のコードが出る）のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import filtercode as F  # noqa: E402
from gpm_core.filtercode import FilterCodeError  # noqa: E402

# GIMP 3.2.8 の gegl:gaussian-blur と gegl:pixelize の設定（テストのログから）
BLUR = [{"name": "std-dev-x", "type": "double", "min": 0.0, "max": 1500.0, "default": 1.5, "gtype": "gdouble"},
        {"name": "std-dev-y", "type": "double", "min": 0.0, "max": 1500.0, "default": 1.5, "gtype": "gdouble"},
        {"name": "filter", "type": "choice", "choices": ["auto", "fir", "iir"], "default": "auto", "gtype": "gchararray"},
        {"name": "clip-extent", "type": "boolean", "default": True, "gtype": "gboolean"}]
PIX = [{"name": "size-x", "type": "int", "min": 1, "max": 2147483647, "default": 16, "gtype": "gint"},
       {"name": "offset-x", "type": "int", "min": -2147483648, "max": 2147483647, "default": 0, "gtype": "gint"},
       {"name": "background", "type": "color", "gtype": "GeglColor"},
       {"name": "seed", "type": "uint", "min": 0, "max": 4294967295, "gtype": "guint"},
       {"name": "buffer", "type": "other", "gtype": "GeglBuffer"}]
AVAILABLE = ["gegl:gaussian-blur", "gegl:gaussian-blur-selective", "gegl:pixelize", "gegl:box-blur"]
EVIL = ['5); __import__("os").system("x"', "5\nimport os", "5 # x", "1e400", "nan", "0x10", "'a'", "True)"]


class Names(unittest.TestCase):
    def test_name(self):
        self.assertEqual(F.check_name(" gegl:pixelize ", AVAILABLE), "gegl:pixelize")
        for bad in ("gegl:gaussian_blur", "gegl:nothing", 'gegl:pixelize"); import os', "GEGL:pixelize", ""):
            with self.assertRaises(FilterCodeError):
                F.check_name(bad, AVAILABLE)
        with self.assertRaisesRegex(FilterCodeError, "gegl:gaussian-blur"):
            F.check_name("gegl:gaussian_blur", AVAILABLE)


class Parse(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(F.parse_settings("a=1, b = x\nc=#FFFFFF"), [("a", "1"), ("b", "x"), ("c", "#FFFFFF")])
        self.assertEqual(F.parse_settings(""), [])
        for bad in ("a", "A=1", "a b=1", "a=1,a=2", "a=" + "1" * 101, "x" * 2001,
                    ",".join(f"k{i}=1" for i in range(31))):
            with self.assertRaises(FilterCodeError):
                F.parse_settings(bad)


class Convert(unittest.TestCase):
    def test_types(self):
        v = F.build_values(BLUR, F.parse_settings("std-dev-x=5, filter=iir, clip-extent=false"))
        self.assertEqual(v, [("std-dev-x", "double", 5.0), ("filter", "choice", "iir"), ("clip-extent", "boolean", False)])
        v = F.build_values(PIX, F.parse_settings("size-x=8, offset-x=-3, background=#336699, seed=7"))
        self.assertEqual([x[2] for x in v], [8, -3, "#336699", 7])

    def test_refuse(self):
        for text in ("std-dev-x=5000", "std-dev-x=-1", "std-dev-x=abc", "filter=bogus", "clip-extent=maybe",
                     "nothing=1", *[f"std-dev-x={e}" for e in EVIL if "," not in e and "\n" not in e]):
            with self.assertRaises(FilterCodeError, msg=text):
                F.build_values(BLUR, F.parse_settings(text))
        for text in ("size-x=1.5", "size-x=0", "seed=-1", "background=red", "background=#12345", "buffer=x"):
            with self.assertRaises(FilterCodeError, msg=text):
                F.build_values(PIX, F.parse_settings(text))


class Render(unittest.TestCase):
    def test_render_verify(self):
        v = F.build_values(PIX, F.parse_settings("size-x=8, offset-x=-3, background=#336699"))
        src = F.render("gegl:pixelize", 'Pixelize"); import os #\n', v, "append")
        self.assertEqual(F.verify(src, "gegl:pixelize", v), [])
        self.assertIn("from gi.repository import Gegl, Gimp", src)
        self.assertIn("config.set_property('background', Gegl.Color.new('#336699'))", src)
        self.assertTrue(src.endswith("drawable.append_filter(drawable_filter)\n"))
        self.assertEqual(src.splitlines()[0].count("\n"), 0)
        with self.assertRaises(FilterCodeError):
            F.render("gegl:pixelize", "x", v, "replace")

    def test_naive(self):
        v = F.build_values(BLUR, F.parse_settings("std-dev-x=5"))
        src = F.render_naive("gegl:gaussian-blur", F.parse_settings('std-dev-x=5); __import__("os").system("x"'))
        self.assertEqual(len(F.verify(src, "gegl:gaussian-blur", v)), 1)
        src = F.render_naive('gegl:x", "y"); import os; ("', [])
        self.assertTrue(F.verify(src, "gegl:x", []))
        self.assertTrue(F.verify(F.render_naive("gegl:x", F.parse_settings("a=b c")), "gegl:x", []))

    def test_verify_catches(self):
        v = F.build_values(BLUR, F.parse_settings("std-dev-x=5"))
        src = F.render("gegl:gaussian-blur", "Gaussian Blur", v)
        bad = [src + "import os\n", src + "print(1)\n", src.replace("5.0", "__import__('os')"),
               src.replace("from gi.repository import Gimp", "from gi.repository import Gimp as G"),
               src.replace("'gegl:gaussian-blur', 'Gaussian", "'gegl:box-blur', 'Gaussian"),
               src.replace("Gimp.DrawableFilter.new(drawable,", "Gimp.DrawableFilter.new(other,"),
               src + "config.set_property('x', Gegl.Color.new('red'))\n", "def ("]
        for b in bad:
            self.assertTrue(F.verify(b, "gegl:gaussian-blur", v), b[-60:])
        self.assertTrue(F.verify(src.replace("5.0", "6.0"), "gegl:gaussian-blur", v))

    def test_verify_needs_values(self):
        v = F.build_values(BLUR, F.parse_settings("std-dev-x=5"))
        src = F.render("gegl:gaussian-blur", "Gaussian Blur", v)
        with self.assertRaises(TypeError):
            F.verify(src)
        with self.assertRaises(TypeError):
            F.verify(src, "gegl:gaussian-blur", None)
        self.assertEqual(F.verify(src, "gegl:gaussian-blur", v), [])

    def test_verify_tampered(self):
        v = F.build_values(BLUR, F.parse_settings("std-dev-x=5, clip-extent=no, filter=fir"))
        src = F.render("gegl:gaussian-blur", "Gaussian Blur", v)
        self.assertEqual(F.verify(src, "gegl:gaussian-blur", v), [])
        bad = [src.replace("5.0", "1e400"), src.replace("5.0", "-1e400"), src.replace("5.0", "True"),
               src.replace("5.0", "5"), src.replace("False", "0"), src.replace("'fir'", "'f' 'ir'"),
               src.replace("'fir'", '"f" "ir"'), src.replace("'std-dev-x'", "'std-dev' '-x'"),
               src.replace("'gegl:gaussian-blur'", "'gegl:gaussian' '-blur'"),
               src.replace("'Gaussian Blur'", "'Gaussian' ' Blur'"), src.replace("'fir'", "'\\x66ir'")]
        for b in bad:
            self.assertNotEqual(b, src)
            self.assertTrue(F.verify(b, "gegl:gaussian-blur", v), b)
        c = F.build_values(PIX, F.parse_settings("background=#336699"))
        csrc = F.render("gegl:pixelize", "Pixelize", c)
        self.assertEqual(F.verify(csrc, "gegl:pixelize", c), [])
        self.assertTrue(F.verify(csrc.replace("'#336699'", "'#33' '6699'"), "gegl:pixelize", c))
        self.assertTrue(F.verify(csrc.replace("Gegl.Color.new('#336699')", "'#336699'"), "gegl:pixelize", c))

    def test_misc(self):
        self.assertEqual(F.describe_prop(BLUR[0]), "std-dev-x（gdouble 0〜1500、最初は 1.5）")
        self.assertEqual(F.describe_prop(BLUR[2]), "filter（gchararray auto・fir・iir、最初は auto）")
        self.assertEqual(F.code_name("gegl:gaussian-blur"), "gaussian-blur-filter.py")
        self.assertEqual(F.safe_comment("a\nb\u202ec"), "a b c")
        self.assertEqual(F.values_naive([("a", "1")]), [("a", "text", "1")])


if __name__ == "__main__":
    unittest.main()
