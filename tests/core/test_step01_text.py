# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-11・1-12 の共通部品（gpm_core.text・fontinfo・strictjson）のテスト（GIMP なしで動く）。

フォントのファイルは同梱しない。テストに使うフォントは、ここで最小の形を組み立てる。
"""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import fontinfo, text  # noqa: E402
from gpm_core.strictjson import RecipeError  # noqa: E402

RECIPE = REPO / "code" / "step01" / "gpm-text-replace" / "recipes" / "example-2026.json"


def name_table(records):
    """records: [(platform, encoding, lang, name_id, str)]"""
    data, recs = b"", b""
    for p, e, l, n, s in records:
        raw = s.encode("utf-16-be") if p in (0, 3) else s.encode("mac_roman")
        recs += struct.pack(">HHHHHH", p, e, l, n, len(raw), len(data))
        data += raw
    return struct.pack(">HHH", 0, len(records), 6 + len(recs)) + recs + data


def os2_table(fs_type):
    return struct.pack(">HhHHH", 4, 500, 400, 5, fs_type) + b"\0" * 86


def sfnt(tables, sig=b"\x00\x01\x00\x00"):
    tags = sorted(tables)
    head = sig + struct.pack(">HHHH", len(tags), 0, 0, 0)
    off = 12 + 16 * len(tags)
    dirs, body = b"", b""
    for t in tags:
        d = tables[t]
        dirs += t + struct.pack(">III", 0, off + len(body), len(d))
        body += d + b"\0" * (-len(d) % 4)
    return head + dirs + body


def sample_font(fs_type=0, license_text="This Font Software is licensed under the SIL Open Font License, Version 1.1."):
    names = [(3, 1, 0x409, 1, "Test Sans"), (3, 1, 0x409, 2, "Bold"), (3, 1, 0x409, 4, "Test Sans Bold"),
             (3, 1, 0x409, 5, "Version 1.000"), (3, 1, 0x411, 1, "テスト ゴシック"),
             (3, 1, 0x409, 13, license_text), (3, 1, 0x409, 14, "https://openfontlicense.org")]
    return sfnt({b"name": name_table(names), b"OS/2": os2_table(fs_type)})


class FontInfoTest(unittest.TestCase):
    def test_read(self):
        [face] = fontinfo.read_font_bytes(sample_font())
        self.assertEqual(face.kind, "TrueType")
        self.assertEqual(face.family, "Test Sans")
        self.assertEqual(face.names["full_name"], "Test Sans Bold")
        self.assertEqual(face.names_ja["family"], "テスト ゴシック")
        self.assertEqual(face.fs_type, 0)
        self.assertIn("SIL Open Font License", fontinfo.license_hint(face))

    def test_fs_type_text(self):
        self.assertIn("制限あり", fontinfo.fs_type_text(2))
        self.assertIn("プレビューと印刷", fontinfo.fs_type_text(4))
        self.assertIn("サブセット不可", fontinfo.fs_type_text(8 | 0x100))
        self.assertIn("仕様にない値", fontinfo.fs_type_text(6))
        self.assertIn("仕様にない値", fontinfo.fs_type_text(0x0010))
        self.assertIn("印なし", fontinfo.fs_type_text(None))

    def test_license_hints(self):
        [face] = fontinfo.read_font_bytes(sample_font(license_text=""))
        face.names.pop("license_url")
        self.assertIn("空", fontinfo.license_hint(face))

    def test_collection(self):
        one = sample_font()
        # ttcf：2つのフォントが、同じ表を指す
        body = one[12:]
        head = b"ttcf" + struct.pack(">HHI", 1, 0, 2) + struct.pack(">II", 20, 20)
        # 表の位置は、集まりのファイルの先頭からの位置にする
        n = struct.unpack(">H", one[4:6])[0]
        dirs = bytearray(one[12:12 + 16 * n])
        for i in range(n):
            o = struct.unpack_from(">I", dirs, 16 * i + 8)[0]
            struct.pack_into(">I", dirs, 16 * i + 8, o + 20)
        data = head + one[:12] + bytes(dirs) + body[16 * n:]
        faces = fontinfo.read_font_bytes(data)
        self.assertEqual([f.index for f in faces], [0, 1])
        self.assertEqual(faces[1].family, "Test Sans")

    def test_rejects(self):
        good = sample_font()
        bad = [
            b"",
            b"hello world, not a font",
            b"wOFF" + good[4:],
            b"wOF2" + good[4:],
            good[:40],                                        # 途中で終わる
            good[:4] + struct.pack(">H", 0) + good[6:],        # 表が0個
            good[:4] + struct.pack(">H", 999) + good[6:],      # 表が多すぎる
            b"ttcf" + struct.pack(">HHI", 1, 0, 9999) + b"\0" * 8,
        ]
        # 表の位置が、ファイルの外を指す
        broken = bytearray(good)
        struct.pack_into(">I", broken, 12 + 8, 10 ** 9)
        bad.append(bytes(broken))
        for b in bad:
            with self.assertRaises(fontinfo.FontInfoError, msg=b[:12]):
                fontinfo.read_font_bytes(b)

    def test_bad_name_record_is_skipped(self):
        names = name_table([(3, 1, 0x409, 1, "Ok")])
        names = names[:6] + names[6:16] + struct.pack(">H", 60000) + names[18:]   # 文字の位置を外へ
        [face] = fontinfo.read_font_bytes(sfnt({b"name": names}))
        self.assertEqual(face.names, {})
        self.assertIsNone(face.fs_type)

    def test_control_chars_cleaned(self):
        names = name_table([(3, 1, 0x409, 1, "Evil\x1b[31mFont")])
        [face] = fontinfo.read_font_bytes(sfnt({b"name": names}))
        self.assertNotIn("\x1b", face.family)

    def test_file_limits(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.ttf"
            f.write_bytes(sample_font())
            self.assertEqual(len(fontinfo.read_font_file(f)), 1)
            link = Path(d) / "b.ttf"
            os.symlink(f, link)
            with self.assertRaises(fontinfo.FontInfoError):
                fontinfo.read_font_file(link)


class TextCheckTest(unittest.TestCase):
    def test_bad_chars(self):
        for s in ["a\u202eb", "a\u200bb", "a\x00", "a\x07", "\ufeffa", "a\ud800"]:
            with self.assertRaises(text.TextError, msg=repr(s)):
                text.check_user_text("x", s, 100)
        self.assertEqual(text.check_user_text("x", "2行\nめ", 100, allow_newline=True), "2行\nめ")
        with self.assertRaises(text.TextError):
            text.check_user_text("x", "2行\nめ", 100)

    def test_font_name(self):
        self.assertEqual(text.check_font_name("f", "Noto Sans CJK JP Regular"), "Noto Sans CJK JP Regular")
        for s in ["", " ", " Noto", 'A" size="9', "<b>", "a&b", "x" * 101]:
            with self.assertRaises(text.TextError, msg=s):
                text.check_font_name("f", s)


class ReplaceTest(unittest.TestCase):
    def test_simultaneous(self):
        self.assertEqual(text.replace_plain("AB", [("A", "B"), ("B", "C")]), ("BC", 2))

    def test_longest_first(self):
        self.assertEqual(text.replace_plain("2025年度", [("2025", "X"), ("2025年度", "2026年度")])[0], "2026年度")

    def test_literal_only(self):
        self.assertEqual(text.replace_plain("a.b a*b", [(".", "!"), ("*", "?")])[0], "a!b a?b")
        self.assertEqual(text.replace_plain("(a+)+$", [("(a+)+$", "ok")])[0], "ok")

    def test_case(self):
        self.assertEqual(text.replace_plain("Gimp GIMP gimp", [("gimp", "GIMP")], match_case=False),
                         ("GIMP GIMP GIMP", 3))
        self.assertEqual(text.replace_plain("Gimp GIMP gimp", [("gimp", "GIMP")]), ("Gimp GIMP GIMP", 1))

    def test_length_limit(self):
        with self.assertRaises(text.TextError):
            text.replace_plain("a" * 100, [("a", "b" * 200)])

    def test_markup(self):
        rule = text.make_rule("Sans-serif", "Noto Sans CJK JP Regular", "2025", "2026")
        mk = '<markup>2025<span font="Sans-serif 20">20<b>25</b></span> A&lt;B &amp;</markup>'
        new, nt, nf = text.replace_markup(mk, rule)
        self.assertEqual(new, '<markup>2026<span font="Noto Sans CJK JP Regular 20">20<b>25</b></span> A&lt;B &amp;</markup>')
        self.assertEqual((nt, nf), (1, 1))           # タグをまたぐ 2025 は見つけない

    def test_markup_escape_and_tags(self):
        rule = text.make_rule("", "", "B", "<i>&")
        new, nt, _ = text.replace_markup('<markup><span font="B">A&lt;B</span></markup>', rule)
        self.assertEqual(new, '<markup><span font="B">A&lt;&lt;i&gt;&amp;</span></markup>')
        self.assertEqual(nt, 1)
        rule = text.make_rule("", "", "span", "x")
        self.assertEqual(text.replace_markup("<markup><span>a</span></markup>", rule)[1], 0)   # タグの中は見ない

    def test_markup_fonts(self):
        self.assertEqual(text.markup_fonts('<markup><span font="A 12">x</span><span face="B">y</span></markup>'),
                         ["A", "B"])

    def test_make_rule(self):
        r = text.make_rule("", "Noto Sans CJK JP Regular", "", "")
        self.assertEqual(text.target_font(r, "anything"), "Noto Sans CJK JP Regular")
        for args in [("A", "", "", ""), ("", "", "", "x"), ("", "", "", "")]:
            with self.assertRaises(text.TextError):
                text.make_rule(*args)


class RecipeTest(unittest.TestCase):
    def test_example(self):
        r = text.load_recipe_file(RECIPE)
        self.assertEqual(r.pairs[0], ("2025年度", "2026年度"))
        self.assertEqual(text.target_font(r, "Sans-serif"), "Noto Sans CJK JP Regular")
        self.assertIsNone(text.target_font(r, "Other"))

    def test_rejects(self):
        bad = [
            '{"version":2,"replace":[{"find":"a","with":"b"}]}',
            '{"version":1}',
            '{"version":1,"replace":[{"find":"a","with":"b","regex":true}]}',
            '{"version":1,"replace":[{"find":"","with":"b"}]}',
            '{"version":1,"replace":[{"find":"a","with":"b"},{"find":"a","with":"c"}]}',
            '{"version":1,"replace":[{"find":"a\\u202e","with":"b"}]}',
            '{"version":1,"replace":[{"find":"a","with":"b"}],"match_case":"yes"}',
            '{"version":1,"replace":[{"find":"a","with":"b"}],"match_case":NaN}',
            '{"version":1,"version":1,"replace":[{"find":"a","with":"b"}]}',
            '{"version":1,"fonts":[{"from":"*","to":"A"},{"from":"B","to":"C"}]}',
            '{"version":1,"fonts":[{"from":"A","to":"B\\" x=\\"1"}]}',
            '{"version":1,"replace":[%s]}' % ",".join('{"find":"f%d","with":"x"}' % i for i in range(51)),
            '{"version":1,"replace":[{"find":"%s","with":"x"}]}' % ("a" * 201),
        ]
        for b in bad:
            with self.assertRaises(RecipeError, msg=b[:70]):
                text.load_recipe_text(b)


class StampTest(unittest.TestCase):
    def test_text(self):
        self.assertEqual(text.check_stamp_text("確認済印"), ["確", "認", "済", "印"])
        for s in ["", "か\u3099", "確認済印鑑", "済 印", "\u202e済", "済\u200d"]:
            with self.assertRaises(text.TextError, msg=repr(s)):
                text.check_stamp_text(s)
        self.assertEqual(text.check_stamp_text("が"), ["が"])        # 1文字にまとまった「が」はよい

    def test_inner_box(self):
        self.assertEqual(text.stamp_inner_box(346, "circle", 22), (76, 76, 193, 193))
        self.assertEqual(text.stamp_inner_box(386, "square", 23), (38, 38, 310, 310))
        with self.assertRaises(text.TextError):
            text.stamp_inner_box(100, "star", 5)

    def test_cells(self):
        box = (0, 0, 200, 200)
        self.assertEqual(text.stamp_cells(1, box), [box])
        self.assertEqual(text.stamp_cells(2, box), [(0, 0, 200, 100), (0, 100, 200, 100)])
        self.assertEqual(text.stamp_cells(4, box)[:2], [(100, 0, 100, 100), (100, 100, 100, 100)])  # 右の列から
        with self.assertRaises(text.TextError):
            text.stamp_cells(5, box)

    def test_color(self):
        self.assertEqual(text.check_color("#C53D43"), "#C53D43")
        for c in ["red", "#C53D4", "#C53D43;", "C53D43"]:
            with self.assertRaises(text.TextError):
                text.check_color(c)


if __name__ == "__main__":
    unittest.main()
