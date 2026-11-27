# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-26（フォントのライセンス確認メモ）のテスト。GIMP なしで動く。"""
import csv
import io
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import fontinfo  # noqa: E402
from gpm_core import fontmemo as M  # noqa: E402
from gpm_core.fontmemo import MemoError  # noqa: E402


def sample_font(full="GPM Sample Sans Regular", family="GPM Sample Sans", sub="Regular",
                license_text="All rights reserved.", fs_type=0):
    """作り物のフォント（名前の表と OS/2 の表だけ）。"""
    records = [(0, "Copyright 2026 Sample Foundry"), (1, family), (2, sub), (4, full), (13, license_text)]
    data, recs = b"", b""
    for n, s in records:
        raw = s.encode("utf-16-be")
        recs += struct.pack(">HHHHHH", 3, 1, 0x409, n, len(raw), len(data))
        data += raw
    tables = {b"name": struct.pack(">HHH", 0, len(records), 6 + len(recs)) + recs + data,
              b"OS/2": struct.pack(">HhHHH", 4, 500, 400, 5, fs_type) + b"\0" * 86}
    tags = sorted(tables)
    head = b"\x00\x01\x00\x00" + struct.pack(">HHHH", len(tags), 0, 0, 0)
    off, dirs, body = 12 + 16 * len(tags), b"", b""
    for t in tags:
        d = tables[t]
        dirs += t + struct.pack(">III", 0, off + len(body), len(d))
        body += d + b"\0" * (-len(d) % 4)
    return head + dirs + body


def memo_text(rows, header=M.HEADER):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def row(font, manual=("", "", "", "", "")):
    return [font, "見出し", "春", "", "", "", "", "", *manual]


class Names(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(M.norm("  Noto　Sans  CJK JP\tBold "), "noto sans cjk jp bold")
        self.assertEqual(M.norm("ＧＰＭ Sample"), "gpm sample")
        self.assertEqual(M.norm(None), "")

    def test_face_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.ttf"
            p.write_bytes(sample_font(full="GPM Sample Sans Bold", sub="Bold"))
            face = fontinfo.read_font_file(p)[0]
        keys = M.face_keys(face)
        self.assertIn("gpm sample sans bold", keys)
        self.assertEqual(len(keys), len(set(keys)))


class Scan(unittest.TestCase):
    def test_scan_and_match(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "GPMSample-Regular.ttf").write_bytes(sample_font())
            (d / "broken.otf").write_bytes(b"not a font" * 10)
            (d / "readme.txt").write_text("x")
            (d / "sub").mkdir()
            (d / "sub" / "Other.ttf").write_bytes(sample_font(full="Other Regular", family="Other"))
            os.symlink(d / "GPMSample-Regular.ttf", d / "link.ttf")
            index, problems = M.scan_fonts(d)
            self.assertEqual(index[M.norm("GPM Sample Sans Regular")][0], "GPMSample-Regular.ttf")
            self.assertNotIn("other regular", index)
            self.assertEqual(len(problems), 1)
            self.assertTrue(problems[0].startswith("broken.otf："))
            self.assertIsNone(M.match_naive("GPM Sample Sans Regular", d))
            os.symlink(d, Path(d.parent) / (d.name + "-link"))
            try:
                with self.assertRaises(MemoError):
                    M.scan_fonts(Path(d.parent) / (d.name + "-link"))
            finally:
                os.unlink(Path(d.parent) / (d.name + "-link"))
            with self.assertRaises(MemoError):
                M.scan_fonts(d / "none")

    def test_judge_naive_is_wrong(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.ttf"
            p.write_bytes(sample_font(license_text="Use in printed matter for sale requires a commercial license."))
            face = fontinfo.read_font_file(p)[0]
        self.assertEqual(M.judge_naive(face), "使える")
        self.assertNotIn("Open Font License", fontinfo.license_hint(face))


class Collect(unittest.TestCase):
    def test_collect(self):
        u = M.collect([("本文", "A", [], "4月6日から", True), ("見出し", "A", [], "春", True),
                       ("日付", "B", ["C", "A"], "申込 3月末まで締め切り厳守です", True),
                       ("下書き", "D", [], "", False), ("空", "", [], "x", True)])
        self.assertEqual(list(u), ["A", "B", "C", "D"])
        self.assertEqual(u["A"]["layers"], ["本文", "見出し", "日付"])
        self.assertEqual(u["A"]["sample"], "4月6日から")
        self.assertEqual(u["B"]["sample"], "申込 3月末まで締め切り…")
        self.assertEqual(u["D"]["layers"], ["下書き（見えない）"])

    def test_layers_text(self):
        self.assertEqual(M.layers_text(["a", "b"]), "a・b")
        self.assertEqual(M.layers_text(list("abcdefg")), "a・b・c・d・e ほか 2 枚")


class Previous(unittest.TestCase):
    def test_unescape(self):
        self.assertEqual(M.unescape_cell("'=社内"), "=社内")
        self.assertEqual(M.unescape_cell("'''=社内"), "'''=社内")  # safe_cell がつけた形でなければ外さない
        self.assertEqual(M.unescape_cell("'ふつう"), "'ふつう")
        self.assertEqual(M.unescape_cell("OFL"), "OFL")

    def test_read(self):
        text = memo_text([row("A", ("OFL", "", "", "", "'=社内で確認済み")), row("B")])
        prev = M.read_previous_text("\ufeff" + text)
        self.assertEqual(prev, {"A": ["OFL", "", "", "", "=社内で確認済み"]})
        rows = M.make_rows({"A": {"layers": ["見出し"], "sample": ""}}, None, prev)
        self.assertEqual(rows[0][8], "OFL")
        self.assertEqual(rows[0][3], "（フォントのフォルダを選んでいない）")

    def test_refuse(self):
        bad = [memo_text([], header=("名前", "ライセンス")), "",
               memo_text([row("A")[:5]]),
               memo_text([row("A")] * (M.MAX_MEMO_ROWS + 1)),
               memo_text([row("x" * (M.MAX_CELL + 1))]),
               "x" * (M.MAX_MEMO_BYTES + 1)]
        for t in bad:
            with self.assertRaises(MemoError):
                M.read_previous_text(t)

    def test_decode(self):
        text = memo_text([row("A", ("OFL", "", "", "", "確認済み"))])
        self.assertEqual(M.decode_memo(text.encode("utf-8"))[1], "UTF-8")
        s, enc = M.decode_memo(text.encode("cp932"))
        self.assertEqual((s, enc), (text, "Shift_JIS（cp932）"))
        with self.assertRaises(MemoError):
            M.decode_memo(b"\x81\x7f\xff")

    def test_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "memo.csv"
            p.write_bytes(memo_text([row("A", ("OFL", "", "", "", ""))]).encode("cp932"))
            with self.assertRaises(UnicodeDecodeError):
                M.read_previous_naive(p)
            prev, enc = M.read_previous_file(p)
            self.assertEqual((prev, enc), ({"A": ["OFL", "", "", "", ""]}, "Shift_JIS（cp932）"))
            os.symlink(p, Path(d) / "link.csv")
            with self.assertRaises(MemoError):
                M.read_previous_file(Path(d) / "link.csv")
            big = Path(d) / "big.csv"
            big.write_bytes(b"x" * (M.MAX_MEMO_BYTES + 1))
            with self.assertRaises(MemoError):
                M.read_previous_file(big)

    def test_make_rows_with_index(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "s.ttf").write_bytes(sample_font())
            index, _ = M.scan_fonts(d)
        rows = M.make_rows({"GPM Sample Sans Regular": {"layers": ["a"], "sample": "x"},
                            "Missing": {"layers": ["b"], "sample": ""}}, index, {})
        self.assertEqual(rows[0][3], "s.ttf（中の 1 番目）")
        self.assertEqual(rows[1][3], "（見つからず）")
        self.assertEqual(len(rows[0]), len(M.HEADER))
        self.assertEqual(M.memo_name("flyer"), "flyer-font-license.csv")


if __name__ == "__main__":
    unittest.main()
