# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-20 文字のスタイル（core.textstyle）の単体テスト。GIMP なしで動く
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import textstyle as ts  # noqa: E402


def style(**kw):
    d = {"format": ts.FORMAT, "version": ts.VERSION, "name": "テスト"}
    d.update(kw)
    return d


class Check(unittest.TestCase):
    def test_builtin_roundtrip(self):
        for s in ts.BUILTIN.values():
            self.assertEqual(ts.load_text(ts.dump(s)), ts.check(s))

    def test_only_written_fields(self):
        s = ts.check(style(color="#FF0000"))
        self.assertEqual(s["color"], "#ff0000")
        self.assertNotIn("font", s)
        self.assertNotIn("size_px", s)

    def test_bad_values(self):
        bad = [style(), style(size_px=0), style(size_px=5000), style(size_px=True), style(size_px="12"),
               style(color="red"), style(color="#12345"), style(justify="middle"), style(font=" Sans"),
               style(font='Sans"><x'), style(font="Sans\u202e"), style(name=""), style(name="\u3164\u3000"),
               style(name="x" * 61), style(letter_spacing=1e9), style(evil=1), style(size_px=float("nan")),
               {"format": "other", "version": 1, "name": "x", "size_px": 12}, [1, 2]]
        for d in bad:
            with self.assertRaises(ts.StyleError, msg=repr(d)[:80]):
                ts.check(d)

    def test_text_rules(self):
        for s in ['{"format": "gpm-textstyle", "version": 1, "name": "a", "size_px": NaN}',
                  '{"format": "gpm-textstyle", "version": 1, "name": "a", "name": "b", "size_px": 1}',
                  '{"format": "gpm-textstyle", "version": 1, "name": "a", "size_px": 1' + "0" * 5000 + "}",
                  "[" * 100000, "{" + " " * (ts.MAX_BYTES + 1) + "}", "not json"]:
            with self.assertRaises(ts.StyleError):
                ts.load_text(s)


class Files(unittest.TestCase):
    def test_file_rules(self):
        with tempfile.TemporaryDirectory() as d:
            good = Path(d, "a.gpm-textstyle.json")
            good.write_text(json.dumps(style(size_px=20)), encoding="utf-8")
            self.assertEqual(ts.load_file(good)["size_px"], 20.0)
            link = Path(d, "link.json")
            link.symlink_to(good)
            fifo = Path(d, "fifo.json")
            os.mkfifo(fifo)
            big = Path(d, "big.json")
            big.write_text(" " * (ts.MAX_BYTES + 10), encoding="utf-8")
            sjis = Path(d, "sjis.json")
            sjis.write_bytes(json.dumps(style(size_px=20), ensure_ascii=False).encode("cp932"))
            for p in (link, fifo, big, sjis, Path(d, "none.json")):
                with self.assertRaises(ts.StyleError, msg=p.name):
                    ts.load_file(p)

    def test_file_name(self):
        self.assertEqual(ts.file_name("見出し"), "見出し.gpm-textstyle.json")
        self.assertNotIn("/", ts.file_name("../../x"))
        self.assertEqual(ts.file_name("\u3164\u2800"), "style.gpm-textstyle.json")


class Units(unittest.TestCase):
    def test_to_px(self):
        self.assertEqual(ts.to_px(12, 72, 300), 50.0)       # 12pt は 300dpi で 50px
        self.assertEqual(ts.to_px(12, 72, 72), 12.0)
        self.assertEqual(ts.to_px(12, 0, 300), 12.0)        # 画素の単位はそのまま

    def test_describe(self):
        self.assertEqual(ts.describe(ts.check(style(size_px=16, justify="fill"))),
                         ["スタイル「テスト」：大きさ 16px・両端そろえ"])


if __name__ == "__main__":
    unittest.main()
