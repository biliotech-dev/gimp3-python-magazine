# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import tempfile
import unittest
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import merge as M
from gpm_core.merge import MergeError


class DecodeTest(unittest.TestCase):
    def test_bom_removed(self):
        text, enc = M.decode_csv("名前\n田中\n".encode("utf-8-sig"))
        self.assertEqual((text[0], enc), ("名", "UTF-8"))

    def test_sjis(self):
        text, enc = M.decode_csv("名前\n田中\n".encode("cp932"))
        self.assertTrue(text.startswith("名前") and "Shift_JIS" in enc)

    def test_too_big_and_unreadable(self):
        with self.assertRaises(MergeError):
            M.decode_csv(b"a" * (M.MAX_BYTES + 1))
        with self.assertRaises(MergeError):
            M.decode_csv(b"\x81\x00\xff\xfe\x80")

    def test_naive_keeps_bom(self):
        self.assertEqual(M.read_table_naive("名前\nx\n".encode("utf-8-sig"))[0], ["\ufeff名前"])


class TableTest(unittest.TestCase):
    def test_read(self):
        h, rows = M.read_table(' 名前 ,写真\n田中,"a, b.png"\n\n山田\n')
        self.assertEqual(h, ["名前", "写真"])
        self.assertEqual(rows, [{"名前": "田中", "写真": "a, b.png"}, {"名前": "山田", "写真": ""}])

    def test_newline_in_cell_ok(self):
        _h, rows = M.read_table('名前\n"1行目\n2行目"\n')
        self.assertEqual(rows[0]["名前"], "1行目\n2行目")

    def test_rejects(self):
        for bad in ("", "名前,\nx,y\n", "a,a\n1,2\n", "a\n" + "x\n" * 501, "a\n" + "x" * 501 + "\n",
                    "a\n\u202ex\n", "a\n1,2\n", "{a}\n1\n", 'a\n"x\n'):
            with self.assertRaises(MergeError, msg=repr(bad[:20])):
                M.read_table(bad)


class PlaceTest(unittest.TestCase):
    def test_placeholder(self):
        self.assertEqual(M.placeholder("{名前}"), "名前")
        self.assertEqual(M.placeholder(" {写真} "), "写真")
        for n in ("名前", "{}", "{ a}", "{a}{b}", "x{a}"):
            self.assertIsNone(M.placeholder(n))

    def test_match(self):
        self.assertEqual(M.match_fields(["a", "b"], ["a", "c"]), (["c"], ["b"]))

    def test_output_stem(self):
        self.assertEqual(M.output_stem({"f": "tanaka"}, "f", 1), "tanaka")
        self.assertEqual(M.output_stem({"f": "../x"}, "f", 7), "_x")
        self.assertEqual(M.output_stem({"f": "con"}, "f", 7), "_con")
        self.assertEqual(M.output_stem({"f": "  "}, "f", 7), "007")
        self.assertEqual(M.output_stem({}, "", 12, 4), "0012")

    def test_fit(self):
        measure = lambda t, s: int(len(t) * s)  # noqa: E731
        self.assertEqual(M.fit_size("abcd", 10, 40, measure), 10)
        self.assertEqual(M.fit_size("abcde", 10, 40, measure), 8.0)
        self.assertIsNone(M.fit_size("abcdefghijk", 10, 40, measure))
        self.assertEqual(M.fit_size("ab\nabcde", 10, 40, measure), 8.0)
        self.assertIsNone(M.fit_size("a", 10, 0, measure))

    def test_contain(self):
        self.assertEqual(M.contain(100, 300, 200, 200), (67, 200, 66, 0))
        self.assertEqual(M.contain(300, 100, 200, 200), (200, 67, 0, 66))


class ImagePathTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "csv"
        self.dir.mkdir()
        (self.dir / "a.png").write_bytes(b"x")
        (self.dir / "sub").mkdir()
        (self.dir / "sub" / "b.png").write_bytes(b"x")
        (Path(self.tmp.name) / "secret.png").write_bytes(b"x")
        os.symlink(self.dir / "a.png", self.dir / "link.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_inside(self):
        self.assertEqual(M.image_path(self.dir, "a.png"), (self.dir / "a.png").resolve())
        self.assertEqual(M.image_path(self.dir, "sub/b.png"), (self.dir / "sub" / "b.png").resolve())

    def test_outside(self):
        for bad in ("../secret.png", "/etc/passwd", "sub/../../secret.png", "link.png", "", "none.png",
                    "C:\\x.png", "sub\\b.png"):
            with self.assertRaises(MergeError, msg=bad):
                M.image_path(self.dir, bad)


if __name__ == "__main__":
    unittest.main()
