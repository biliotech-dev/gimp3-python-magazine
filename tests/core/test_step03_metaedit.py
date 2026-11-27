# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-46 メタデータの一括編集（GIMP なし）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import metaedit as M  # noqa: E402


def iim(rec, ds, v):
    return bytes([0x1C, rec, ds]) + len(v).to_bytes(2, "big") + v


def irb(rid, d):
    pad = b"\x00" if len(d) % 2 else b""
    return b"8BIM" + rid.to_bytes(2, "big") + b"\x00\x00" + len(d).to_bytes(4, "big") + d + pad


def jpeg_with(*blocks):
    seg = M.PS_HEADER + b"".join(blocks)
    return (b"\xff\xd8\xff\xed" + (len(seg) + 2).to_bytes(2, "big") + seg
            + b"\xff\xda\x00\x02xyz\xff\xd9")


class TestMetaEdit(unittest.TestCase):
    def test_keywords(self):
        self.assertEqual(M.parse_keywords("猫、夕焼け, 東京;Cat\ncat ， ＣＡＴ"),
                         ["猫", "夕焼け", "東京", "Cat"])
        self.assertEqual(M.parse_keywords(""), [])
        self.assertEqual(M.parse_keywords("あ" * 21), ["あ" * 21])
        for bad in ("あ" * 22, "a\u202eb", ",".join(f"k{i}" for i in range(51)), None):
            with self.assertRaises(M.MetaEditError, msg=repr(bad)):
                M.parse_keywords(bad)

    def test_merge(self):
        self.assertEqual(M.merge_keywords(["猫", "Tokyo"], ["tokyo", "夕焼け"], "add"),
                         ["猫", "Tokyo", "夕焼け"])
        self.assertEqual(M.merge_keywords(["猫"], ["夕焼け"], "replace"), ["夕焼け"])
        with self.assertRaises(M.MetaEditError):
            M.merge_keywords([f"k{i}" for i in range(50)], ["x"], "add")
        with self.assertRaises(M.MetaEditError):
            M.merge_keywords([], [], "mix")

    def test_fields_and_plan(self):
        f = M.check_fields("Hanako Yamada", "", "夕方の川べり")
        self.assertEqual(f, {"creator": "Hanako Yamada", "description": "夕方の川べり"})
        for bad in ((" a", "", ""), ("あ" * 11, "", ""), ("", "", "x\x07")):
            with self.assertRaises(M.MetaEditError, msg=repr(bad)):
                M.check_fields(*bad)
        p = M.plan_tags(f, ["猫", "夕焼け"])
        self.assertEqual(p.lists["Xmp.dc.creator"], ["Hanako Yamada"])
        self.assertEqual(p.strings["Exif.Image.Artist"], "Hanako Yamada")
        self.assertNotIn("Exif.Image.ImageDescription", p.strings)
        self.assertEqual(p.skipped_exif, ["説明"])
        self.assertEqual(p.lists["Iptc.Application2.Keywords"], ["猫", "夕焼け"])
        self.assertEqual(p.strings["Iptc.Envelope.CharacterSet"], "\x1b%G")
        self.assertNotIn("Iptc.Envelope.CharacterSet", M.plan_tags({}, []).strings)

    def test_describe(self):
        s = M.describe("a.jpg", ["猫"], ["猫", "夕焼け"], {"creator": "x"}, True, "remove", True)
        self.assertEqual(s, "a.jpg：キーワード 1 → 2 個（足す：夕焼け）、作者を書く、"
                            "位置情報：あり → 消す、地名の欄（市・国など）は残ります")
        self.assertTrue(M.is_target("A.JPEG"))
        self.assertFalse(M.is_target("a.png"))

    def test_image_part_and_old(self):
        jpg = b"\xff\xd8\xff\xe1\x00\x04ab\xff\xda\x00\x02xyz\xff\xd9"
        self.assertEqual(M.image_part(jpg), b"\xff\xda\x00\x02xyz\xff\xd9")
        for bad in (b"\x89PNG", b"\xff\xd8\xff\xe1\x00\x40ab"):
            with self.assertRaises(M.MetaEditError):
                M.image_part(bad)
        self.assertEqual(M.keywords_of(["猫", " Tokyo"], ["tokyo", "夕焼け", ""]), ["猫", "Tokyo", "夕焼け"])

    def test_plan_v2(self):
        p = M.plan_tags({"creator": "山田花子", "rights": "(c) Hanako"}, ["海"], "replace")
        self.assertEqual(p.lists["Iptc.Application2.Byline"], ["山田花子"])
        self.assertNotIn("Iptc.Application2.Byline", p.strings)
        self.assertEqual(p.strings["Exif.Image.Copyright"], "(c) Hanako")
        self.assertIn("Exif.Image.Artist", p.clear)
        for t in (M.XP_AUTHOR, M.XP_KEYWORDS, M.LR_HIER):
            self.assertIn(t, p.clear)
        rm, left = M.removed_and_left(p, ["Exif.Image.Artist", M.XP_KEYWORDS], "replace")
        self.assertEqual(rm, ["Exif の作者", "Windows のキーワード（XPKeywords）"])
        self.assertEqual(left, [])
        p2 = M.plan_tags({}, ["海"], "add")
        self.assertEqual(p2.clear, [])
        self.assertEqual(M.removed_and_left(p2, [M.XP_KEYWORDS, M.LR_HIER], "add")[1],
                         ["Windows のキーワード（XPKeywords）", "Lightroom の階層のキーワード（lr:hierarchicalSubject）"])

    def test_keyword_modes(self):
        with self.assertRaises(M.MetaEditError):
            M.merge_keywords(["猫"], [], "replace")
        with self.assertRaises(M.MetaEditError):
            M.merge_keywords(["猫"], ["海"], "clear")
        self.assertEqual(M.merge_keywords(["猫"], [], "clear"), [])
        s = M.describe("a.jpg", ["猫"], [], {}, False, "remove", False, "clear", ["Windows のキーワード（XPKeywords）"])
        self.assertEqual(s, "a.jpg：キーワード 1 → 0 個（全部消す）、消す項目：Windows のキーワード（XPKeywords）")

    def test_read_iptc(self):
        legacy = jpeg_with(irb(0x0404, iim(2, 25, b"caf\xe9") + iim(2, 25, b"sky") + iim(2, 90, b"M\xfcnchen")))
        st = M.read_iptc(legacy)
        self.assertFalse(st.utf8)
        self.assertEqual(st.values["Iptc.Application2.Keywords"], ["café", "sky"])
        self.assertEqual(st.values["Iptc.Application2.City"], ["München"])
        self.assertEqual(st.legacy, ["Iptc.Application2.Keywords", "Iptc.Application2.City"])
        nomark = M.read_iptc(jpeg_with(irb(0x0404, iim(2, 25, "猫".encode()) + iim(2, 25, b"caf\xe9"))))
        self.assertEqual(nomark.values["Iptc.Application2.Keywords"], ["猫", "café"])
        self.assertEqual((nomark.guessed, nomark.legacy), (["Iptc.Application2.Keywords"], ["Iptc.Application2.Keywords"]))
        good = jpeg_with(irb(0x0404, iim(1, 90, b"\x1b%G") + iim(2, 25, "猫".encode())))
        st2 = M.read_iptc(good)
        self.assertTrue(st2.utf8)
        self.assertEqual((st2.values, st2.legacy), ({"Iptc.Application2.Keywords": ["猫"]}, []))
        for bad in (jpeg_with(irb(0x0404, iim(1, 90, b"\x1b%G") + iim(2, 25, b"caf\xe9"))),
                    jpeg_with(irb(0x0404, iim(1, 90, b"\x1b-A") + iim(2, 25, b"caf\xe9"))),
                    jpeg_with(irb(0x0404, iim(2, 200, b"caf\xe9"))),
                    jpeg_with(b"8BIM\x04")):
            with self.assertRaises(M.MetaEditError):
                M.read_iptc(bad)

    def test_strip_irb(self):
        data = jpeg_with(irb(0x0404, iim(2, 25, b"sky")), irb(0x040C, b"THUMB"), irb(0x0409, b"old"))
        self.assertEqual(M.irb_ids(data), {0x0404, 0x040C, 0x0409})
        out, removed = M.strip_irb(data)
        self.assertEqual(removed, [0x0409, 0x040C])
        self.assertEqual(M.irb_ids(out), {0x0404})
        self.assertEqual(M.read_iptc(out).values, {"Iptc.Application2.Keywords": ["sky"]})
        self.assertEqual(M.image_part(out), M.image_part(data))
        only = jpeg_with(irb(0x040C, b"T"))
        out2, _ = M.strip_irb(only)
        self.assertEqual(out2, b"\xff\xd8\xff\xda\x00\x02xyz\xff\xd9")
        self.assertEqual(M.strip_irb(out2), (out2, []))

    def test_iptc_digest(self):
        import hashlib
        old = iim(2, 25, b"sky")
        new = iim(1, 90, b"\x1b%G") + iim(2, 25, b"sea")
        data = jpeg_with(irb(0x0404, new), irb(0x0425, hashlib.md5(old).digest()))
        stored, cur = M.iptc_digest(data)
        self.assertEqual((stored, cur), (hashlib.md5(old).digest(), hashlib.md5(new).digest()))
        out, st = M.fix_iptc_digest(data)
        self.assertEqual(st, "rewritten")
        self.assertEqual(M.iptc_digest(out), (hashlib.md5(new).digest(), hashlib.md5(new).digest()))
        self.assertEqual(M.read_iptc(out).values, {"Iptc.Application2.Keywords": ["sea"]})
        self.assertEqual(M.image_part(out), M.image_part(data))
        self.assertEqual(M.fix_iptc_digest(out), (out, "ok"))
        none = jpeg_with(irb(0x0404, new))
        self.assertEqual(M.fix_iptc_digest(none), (none, "none"))
        lone = jpeg_with(irb(0x0425, b"x" * 16))                      # IPTC がないのに印だけ
        out2, st2 = M.fix_iptc_digest(lone)
        self.assertEqual((st2, M.irb_ids(out2)), ("removed", set()))
        two = jpeg_with(irb(0x0404, old), irb(0x0404, new), irb(0x0425, b"x" * 16))   # IPTC が 2 つ
        out3, st3 = M.fix_iptc_digest(two)
        self.assertEqual((st3, sorted(M.irb_ids(out3))), ("removed", [0x0404]))

    def test_write_new_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = M.write_new_bytes(d, "a.jpg", b"one")
            p2 = M.write_new_bytes(d, "a.jpg", b"two")
            self.assertEqual((p1.name, p2.name), ("a.jpg", "a (2).jpg"))
            self.assertEqual(p2.read_bytes(), b"two")
            victim = os.path.join(d, "victim.txt")
            with open(victim, "w") as f:
                f.write("DO NOT OVERWRITE")

            def swap(target):
                os.unlink(target)
                os.symlink(victim, target)
            with self.assertRaises(M.MetaEditError):
                M.write_new_bytes(d, "b.jpg", b"PHOTO", _between=swap)
            with open(victim) as f:
                self.assertEqual(f.read(), "DO NOT OVERWRITE")
            self.assertTrue(os.path.islink(os.path.join(d, "b.jpg")))   # 人のものは消さない
            os.symlink(victim, os.path.join(d, "c.jpg"))              # 保存先に前からあるリンク
            self.assertEqual(M.write_new_bytes(d, "c.jpg", b"PHOTO").name, "c (2).jpg")
            with open(victim) as f:
                self.assertEqual(f.read(), "DO NOT OVERWRITE")
            p3 = M.write_new_bytes(d, "../x.jpg", b"x")              # 名前は直して、保存先の直下に作る
            self.assertEqual(str(p3.parent), os.path.realpath(d))


if __name__ == "__main__":
    unittest.main()
