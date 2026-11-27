# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# -*- coding: utf-8 -*-
"""core/gpm_core/safety.py のテスト（GIMPなしで動く）。

実行: python3 -m unittest discover -s tests/core -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import safety  # noqa: E402


class TestFilename(unittest.TestCase):
    def test_separators_removed(self):
        self.assertNotIn("/", safety.safe_filename("../../etc/passwd"))
        self.assertNotIn("\\", safety.safe_filename("..\\..\\win.ini"))

    def test_reserved(self):
        self.assertEqual(safety.safe_filename("CON.png"), "_CON.png")
        self.assertEqual(safety.safe_filename("nul"), "_nul")
        self.assertEqual(safety.safe_filename("con.txt"), "_con.txt")
        self.assertEqual(safety.safe_filename("CON .txt"), "_CON .txt")        # 点の前の空白があっても
        self.assertEqual(safety.safe_filename("COM\u00b9.png"), "_COM\u00b9.png")   # 上つき数字の COM¹
        self.assertEqual(safety.safe_filename("CONIN$"), "_CONIN$")
        self.assertEqual(safety.safe_filename("conout$.txt"), "_conout$.txt")
        for ok in ("com10.png", "console.png", "a.con", "lpt0"):
            self.assertEqual(safety.safe_filename(ok), ok)
        self.assertEqual(safety.safe_filename("a.png."), "a.png")              # 名前の最後の点と空白は外す（Windows）
        self.assertEqual(safety.safe_filename("report. "), "report")

    def test_empty_and_dots(self):
        self.assertEqual(safety.safe_filename(" .. "), "output")
        self.assertEqual(safety.safe_filename(".hidden"), "hidden")

    def test_length(self):
        self.assertLessEqual(len(safety.safe_filename("あ" * 500)), safety.MAX_NAME_LENGTH)


class TestJoin(unittest.TestCase):
    def test_inside(self):
        with tempfile.TemporaryDirectory() as d:
            p = safety.safe_join(d, "a", "b.png")
            self.assertTrue(str(p).startswith(str(Path(d).resolve())))

    def test_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(safety.UnsafePathError):
                safety.safe_join(d, "../evil.png")
            with self.assertRaises(safety.UnsafePathError):
                safety.safe_join(d, "/etc/passwd")

    @unittest.skipIf(os.name == "nt", "シンボリックリンクの作成に権限が要る")
    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as outside:
            os.symlink(outside, os.path.join(d, "link"))
            with self.assertRaises(safety.UnsafePathError):
                safety.safe_join(d, "link", "x.png")


class TestNoOverwrite(unittest.TestCase):
    def test_new_name(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.png"
            self.assertEqual(safety.no_overwrite_path(p), p)
            p.write_bytes(b"x")
            self.assertEqual(safety.no_overwrite_path(p).name, "a (2).png")


class TestImageSize(unittest.TestCase):
    def test_ok(self):
        safety.check_image_size(4000, 3000)

    def test_bomb(self):
        with self.assertRaises(safety.ImageTooLargeError):
            safety.check_image_size(50000, 50000)
        with self.assertRaises(safety.ImageTooLargeError):
            safety.check_image_size(0, 10)


class TestCommand(unittest.TestCase):
    def test_string_rejected(self):
        with self.assertRaises(safety.CommandError):
            safety.run_command("echo hi; rm -rf /")

    def test_allowed(self):
        with self.assertRaises(safety.CommandError):
            safety.run_command([sys.executable, "-c", "print(1)"], allowed=["ffmpeg"])
        r = safety.run_command([sys.executable, "-c", "print('ok')"],
                               allowed=[Path(sys.executable).name])
        self.assertEqual(r.stdout.strip(), "ok")

    def test_metachar_is_plain_argument(self):
        r = safety.run_command([sys.executable, "-c", "import sys;print(sys.argv[1])", "a; echo HACK"])
        self.assertEqual(r.stdout.strip(), "a; echo HACK")

    def test_stdin_is_not_inherited(self):
        # 呼んだ側の標準入力に「SECRET」があっても、外部コマンドには渡らない（空のまま、待たずに終わる）
        r_fd, w_fd = os.pipe()
        os.write(w_fd, b"SECRET\n")
        os.close(w_fd)
        saved = os.dup(0)
        try:
            os.dup2(r_fd, 0)
            r = safety.run_command([sys.executable, "-c", "import sys;print(repr(sys.stdin.read()))"], timeout=10)
        finally:
            os.dup2(saved, 0)
            os.close(saved)
            os.close(r_fd)
        self.assertEqual(r.stdout.strip(), "''")


class TestChosenBase(unittest.TestCase):
    """選んだフォルダより上のリンクは 1 回だけ解き、下のリンクは 1 段ずつ断る（macOS の /tmp・Dropbox の形）。"""

    def test_base_above_is_resolved_below_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            real = d / "private" / "tmp"                      # macOS の /tmp → /private/tmp の形
            (real / "work").mkdir(parents=True)
            os.symlink(real, d / "tmp")
            (d / "Library" / "CloudStorage" / "Dropbox").mkdir(parents=True)
            os.symlink(d / "Library" / "CloudStorage" / "Dropbox", d / "Dropbox")
            self.assertEqual(safety.chosen_base(d / "tmp" / "work"), Path(os.path.realpath(real / "work")))
            self.assertEqual(safety.chosen_base(d / "Dropbox"),
                             Path(os.path.realpath(d / "Library" / "CloudStorage" / "Dropbox")))
            with self.assertRaises(FileNotFoundError):
                safety.chosen_base(d / "tmp" / "none")
            with self.assertRaises(ValueError):
                safety.chosen_base("relative/dir")
            base = safety.chosen_base(d / "tmp" / "work")
            self.assertEqual(safety.child_no_link(base, "a", "b.png"), base / "a" / "b.png")   # まだないものは作れる
            os.symlink(d, base / "inside")                    # 選んだフォルダの中に置かれたリンク
            with self.assertRaises(ValueError) as cm:
                safety.child_no_link(base, "inside", "x.png")
            self.assertIn("「inside」がリンク", str(cm.exception))
            for bad in ("..", ".", "", "a/b", "a\\b"):
                with self.assertRaises(ValueError):
                    safety.child_no_link(base, bad)


class TestSecret(unittest.TestCase):
    def test_env(self):
        os.environ["GPM_TEST_KEY"] = "sk-test-1234567890"
        try:
            self.assertEqual(safety.get_secret("GPM_TEST_KEY"), "sk-test-1234567890")
        finally:
            del os.environ["GPM_TEST_KEY"]

    def test_missing(self):
        with self.assertRaises(safety.SecretNotFoundError):
            safety.get_secret("GPM_SURELY_MISSING_KEY")

    def test_bad_name(self):
        with self.assertRaises(ValueError):
            safety.get_secret("rm -rf")

    def test_mask(self):
        self.assertTrue(safety.mask_secret("sk-abcdefghijkl").endswith("ijkl"))
        self.assertNotIn("abcd", safety.mask_secret("sk-abcdefghijkl"))


if __name__ == "__main__":
    unittest.main()


class LooksEmpty(unittest.TestCase):
    """step03i の審査：空白に見える文字だけの名前（一覧で空に見える）を、最初の名前にする。"""

    def test_blank_only_names_become_default(self):
        from gpm_core import safety as S
        for name in ["\u3164", "\u2800\u2800", "\u034f", "\u3000", "\xa0\u3000", " \t", "\u115f\u1160", "\uffa0",
                     ".\u3000.", "\u202e", "\u200b\u3000", "\u0301"]:
            self.assertEqual(S.safe_filename(name, "既定"), "既定", repr(name))
            self.assertEqual(S.looks_empty(name), "." not in name, repr(name))   # 点は見えるが、端の点は消すので結果は同じ

    def test_fillers_inside_names_are_marked(self):
        from gpm_core import safety as S
        self.assertEqual(S.safe_filename("案\u3164A"), "案_A")
        self.assertEqual(S.safe_filename("a\u034fb"), "a_b")
        self.assertEqual(S.safe_filename("\u3000案A\xa0"), "案A")
        self.assertEqual(S.safe_filename("案 A"), "案 A")              # 中の空白はそのまま
        self.assertEqual(S.safe_filename("が"), "が")                  # NFC で 1 文字にまとまる濁点は残る
        self.assertFalse(S.looks_empty("案"))
