# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import ogp as O  # noqa: E402


def mono(t, size):
    return len(t) * size


class OgpTest(unittest.TestCase):
    def test_csv(self):
        data = "title,slug,date\nはじめての GIMP,first-gimp,2026-11-01\n,,\n悪い,../../x,\n長い,A_B,\n".encode("utf-8-sig")
        posts, skipped = O.read_csv(data)
        self.assertEqual(posts, [O.Post("first-gimp", "はじめての GIMP", "2 行目")])
        self.assertEqual([w for w, _ in skipped], ["4 行目", "5 行目"])
        self.assertEqual(O.naive_header(data)[0], "\ufefftitle")
        for bad in (b"name,slug\na,b\n", "title,slug\n件名,a\n".encode("cp932"), b"x" * (O.MAX_CSV_BYTES + 1)):
            with self.assertRaises(O.OgpError):
                O.read_csv(bad)
        many = ("title,slug\n" + "".join(f"t,s{i}\n" for i in range(O.MAX_POSTS + 1))).encode()
        with self.assertRaises(O.OgpError):
            O.read_csv(many)
        _, sk = O.read_csv("title,slug\nab\u202ecd,ok\n".encode())
        self.assertEqual(len(sk), 1)

    def test_front_matter(self):
        p = O.front_matter('---\ntitle: "秋の写真：紅葉を撮る"\ndate: 2026-11-02\n---\n本文\n'.encode(), "autumn-photo.md")
        self.assertEqual(p, O.Post("autumn-photo", "秋の写真：紅葉を撮る", "autumn-photo.md"))
        p = O.front_matter(b"---\ntitle: !!python/object/apply:os.system ['id']\nslug: yaml\n---\n", "a.md")
        self.assertEqual(p.title, "!!python/object/apply:os.system ['id']")
        for bad in (b"title: a\n", b"---\ntitle: a\n", b"---\nslug: ok\n---\n", b"---\ntitle: a\nslug: ../x\n---\n"):
            with self.assertRaises(O.OgpError):
                O.front_matter(bad, "ok.md")
        posts, skipped = O.read_folder([("a.md", b"---\ntitle: A\n---\n"), ("b.md", b"no")])
        self.assertEqual((len(posts), len(skipped)), (1, 1))
        keep, sk = O.dedupe([O.Post("a", "1", "x"), O.Post("a", "2", "y")])
        self.assertEqual((len(keep), sk[0][0]), (1, "y"))

    def test_names(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotEqual(O.naive_path(d, "../../x").resolve().parent, Path(d).resolve())
        self.assertEqual(O.file_name("a-1"), "a-1.png")
        from gpm_core.safety import safe_filename
        self.assertEqual([safe_filename(O.file_name(x)) for x in ("con", "nul")], ["_con.png", "_nul.png"])
        names = ["con", "prn", "aux", "nul"] + [f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)]
        self.assertEqual(len(names), 22)
        for x in names:                                           # COM1〜9・LPT1〜9 も、頭に「_」
            self.assertEqual(safe_filename(O.file_name(x)), f"_{x}.png")
        for x in ("com10", "console", "lpt0", "com", "nul-1"):     # 予約名に見えるだけの名前は、そのまま
            self.assertEqual(safe_filename(O.file_name(x)), f"{x}.png")
        for x, want in (("con.txt", "_con.txt"), ("CON.tar.gz", "_CON.tar.gz"), ("Com1.png", "_Com1.png")):
            self.assertEqual(safe_filename(x), want)              # 拡張子つき・大文字も
        for bad in ("../x", "a/b", "A", "-a", "a-", "", "a" * 81, "a.b", "ａ", None):
            with self.assertRaises(O.OgpError):
                O.file_name(bad)

    def test_fit(self):
        size, lines = O.fit_title("あ" * 30, mono)
        self.assertTrue(all(len(l) * size <= O.TITLE_BOX[2] for l in lines))
        self.assertLessEqual(len(lines), O.MAX_LINES)
        size2, _ = O.fit_title("短い題", mono)
        self.assertEqual(size2, O.SIZES[1])
        _, lines = O.fit_title("あ" * 20 + "。" + "い" * 20, mono)
        self.assertFalse(any(l.startswith("。") for l in lines))
        with self.assertRaises(O.OgpError):
            O.fit_title("あ" * 120, mono)
        size, lines = O.fit_title("GIMP で、写真の空だけを明るくする。マスクを使わない、短い手順", mono)
        self.assertEqual(lines, ["GIMP で、", "写真の空だけを明るくする。", "マスクを使わない、短い手順"])
        self.assertEqual(O.phrase_wrap("あ" * 10 + "、い", 5, lambda t: len(t)), ["あああああ", "ああああ", "あ、い"])


if __name__ == "__main__":
    unittest.main()
