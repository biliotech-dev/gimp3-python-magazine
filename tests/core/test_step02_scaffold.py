# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-27（プラグインのひな形を作る）のテスト。GIMP なしで動く。"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import scaffold as S  # noqa: E402
from gpm_core.scaffold import ScaffoldError  # noqa: E402

EVIL = ['x"; import os; os.system("echo pwned") #', "x'''\nimport os", "a\\", "{MENU_LABEL}", "@@PROC@@", '"""',
        "名前\u3000（全角）", "Ünïcödé…"]


class Ids(unittest.TestCase):
    def test_ok(self):
        for s in ("my-tool", "abc", "a1-b2", "x" * 40):
            self.assertEqual(S.check_id(s), s)

    def test_ng(self):
        for s in ("My_Tool", "my_tool", "ab", "1tool", "-tool", "tool-", "my--tool", "x" * 41, "ツール", "my tool",
                  "gimp", "python-eval", ""):
            with self.assertRaises(ScaffoldError):
                S.check_id(s)

    def test_windows_reserved(self):
        for s in ("con", "CON", "Con", "prn", "aux", "nul", "NUL.txt", "nul.tar.gz", "con.py", "com1", "COM9",
                  "lpt1", "Lpt9.log", "com\u00b9", "LPT\u00b3"):
            self.assertTrue(S.windows_reserved(s), s)
            with self.assertRaises(ScaffoldError) as cm:
                S.check_id(s)
            self.assertIn("Windows", str(cm.exception))
        for s in ("com0", "lpt10", "con-tool", "console", "my-con", "null", "auxiliary"):
            self.assertFalse(S.windows_reserved(s), s)
        for s in ("con-tool", "console", "null"):
            self.assertEqual(S.check_id(s), s)

    def test_suggest(self):
        self.assertEqual(S.suggest_id(" My_Tool "), "my-tool")
        self.assertEqual(S.suggest_id("1st Tool!"), "st-tool")
        self.assertEqual(S.id_naive(" My_Tool "), "My_Tool")


class Texts(unittest.TestCase):
    def test_label(self):
        self.assertEqual(S.check_label("  Add Frame... "), "Add Frame...")
        for bad in ("", "a\nb", "a\tb", "a\u202eb", "a\u2066b", "x" * 61):
            with self.assertRaises(ScaffoldError):
                S.check_label(bad)

    def test_submenu(self):
        for bad in ("a/b", "<Image>", "a_b", ""):
            with self.assertRaises(ScaffoldError):
                S.check_submenu(bad)

    def test_kind(self):
        with self.assertRaises(ScaffoldError):
            S.make_spec("my-tool", "X", kind="filters")
        self.assertEqual(S.make_spec("my-tool", "X", kind="file").menu_path, "<Image>/File/My Tools")


class Render(unittest.TestCase):
    def test_injection(self):
        for label in EVIL:
            spec = S.make_spec("my-tool", label.replace("\n", " "), author=label.replace("\n", " ")[:60])
            src = S.render_plugin(spec)
            self.assertEqual(S.verify_source(src, S.expected_constants(spec)), [], label)
            self.assertEqual(src.count("@@"), 4 * ("@@" in label))   # 入れた値の中の @@…@@ は、置きかえない
            compile(S.render_test(spec), "t.py", "exec")

    def test_naive_breaks(self):
        spec = S.make_spec("my-tool", 'Say "Hi"')
        self.assertTrue(S.verify_source(S.render_plugin_naive(spec), S.expected_constants(spec)))
        evil = S.Spec("my-tool", EVIL[0])
        probs = S.verify_source(S.render_plugin_naive(evil), S.expected_constants(evil))
        self.assertTrue(any("os" in p for p in probs))

    def test_verify_finds(self):
        spec = S.make_spec("my-tool", "X")
        src = S.render_plugin(spec)
        self.assertTrue(S.verify_source(src.replace("import sys", "import sys\nimport subprocess"), S.expected_constants(spec)))
        self.assertTrue(S.verify_source(src + "\neval('1')\n", S.expected_constants(spec)))
        self.assertTrue(S.verify_source(src.replace("MENU_LABEL = 'X'", "MENU_LABEL = 'Y'"), S.expected_constants(spec)))
        self.assertTrue(S.verify_source("def (", {}))

    def test_options(self):
        spec = S.make_spec("my-tool", "X", dialog=False, translation=False, label_ja="無視")
        c = S.expected_constants(spec)
        self.assertEqual((c["USE_DIALOG"], c["TRANSLATION_DOMAIN"]), (False, None))
        names = [r for r, _ in S.plan(spec)]
        self.assertEqual(len(names), 4)
        self.assertEqual(spec.label_ja, "")


class Translation(unittest.TestCase):
    def test_po(self):
        spec = S.make_spec("my-tool", 'Say "Hi" \\ now', label_ja="あいさつ")
        po = S.render_po(spec)
        self.assertIn('msgid "Say \\"Hi\\" \\\\ now"', po)
        self.assertIn('msgstr "あいさつ"', po)
        if shutil.which("msgfmt"):
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "ja.po").write_text(po, encoding="utf-8")
                r = subprocess.run(["msgfmt", "-c", "-o", os.devnull, str(Path(d) / "ja.po")], capture_output=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_mo(self):
        pairs = {"": "Content-Type: text/plain; charset=UTF-8\n", "B": "ビー", "A": "エー", "C": ""}
        mo = S.read_mo(S.compile_mo(pairs))
        self.assertEqual(mo, {"": pairs[""], "A": "エー", "B": "ビー"})
        import gettext, io
        t = gettext.GNUTranslations(io.BytesIO(S.compile_mo(pairs)))
        self.assertEqual(t.gettext("A"), "エー")
        with self.assertRaises(ScaffoldError):
            S.read_mo(b"\0" * 28)


class Write(unittest.TestCase):
    def test_write_and_no_overwrite(self):
        spec = S.make_spec("my-tool", "X", label_ja="エックス")
        files = S.plan(spec)
        with tempfile.TemporaryDirectory() as d:
            a = S.write_project(d, spec, files)
            b = S.write_project(d, spec, files)
            self.assertEqual((a.name, b.name), ("my-tool-project", "my-tool-project (2)"))
            self.assertTrue(os.access(a / "my-tool" / "my-tool.py", os.X_OK))
            self.assertEqual(len([p for p in a.rglob("*") if p.is_file()]), 6)
            os.symlink(d, Path(d) / "link")
            with self.assertRaises(ScaffoldError):
                S.write_project(Path(d) / "link", spec, files)

    def test_outside_and_cleanup(self):
        spec = S.make_spec("my-tool", "X")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ScaffoldError):
                S.write_project(d, spec, [("a.txt", b"1"), ("../out.txt", b"2")])
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_describe(self):
        spec = S.make_spec("my-tool", "X")
        lines = S.describe(spec, S.plan(spec))
        self.assertTrue(lines[0].startswith("プラグインのひな形：my-tool"))


if __name__ == "__main__":
    unittest.main()
