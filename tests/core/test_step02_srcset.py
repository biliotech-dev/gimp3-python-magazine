# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-18（srcset・picture の HTML）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import srcset  # noqa: E402
from gpm_core.srcset import SrcsetError  # noqa: E402


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class TestSrcset(unittest.TestCase):
    def test_parse_widths(self):
        self.assertEqual(srcset.parse_widths("1200, 480,800,480"), [480, 800, 1200])
        self.assertEqual(srcset.parse_widths("480、800"), [480, 800])
        for bad in ("", "abc", "480,8001", "15", ",".join(str(100 + i) for i in range(11))):
            with self.assertRaises(SrcsetError):
                srcset.parse_widths(bad)

    def test_plan(self):
        sizes, skipped = srcset.plan([480, 800, 1200, 1600, 2400], 2000, 1250)
        self.assertEqual(sizes, [(480, 300), (800, 500), (1200, 750), (1600, 1000), (2000, 1250)])
        self.assertEqual(skipped, [2400])
        sizes, skipped = srcset.plan([480, 800], 2000, 1250)
        self.assertEqual((sizes[-1], skipped), ((800, 500), []))
        sizes, skipped = srcset.plan([480, 900, 1600], 900, 600)    # 元と同じ幅があれば、足さない
        self.assertEqual([w for w, _ in sizes], [480, 900])
        sizes, _ = srcset.plan([1600], 900, 600)
        self.assertEqual(sizes, [(900, 600)])
        self.assertEqual(srcset.plan([16], 4000, 1)[0], [(16, 1)])   # 高さは 1px より小さくしない

    def test_checks(self):
        self.assertEqual(srcset.check_choice("both"), ("webp", "jpeg"))
        with self.assertRaises(SrcsetError):
            srcset.check_choice("avif")
        self.assertEqual(srcset.check_sizes(" (width <= 600px) 480px, 800px "), "(width <= 600px) 480px, 800px")
        self.assertEqual(srcset.check_sizes("(max-width: 50em) calc(100vw - 2rem), 50vw"),
                         "(max-width: 50em) calc(100vw - 2rem), 50vw")
        for bad in ("", '100vw" onerror="x', "100vw; x", "100vw\n50vw", "url(x)'", "x" * 301):
            with self.assertRaises(SrcsetError):
                srcset.check_sizes(bad)
        self.assertEqual(srcset.check_alt('  "作品" <1> '), '"作品" <1>')
        for bad in ("a\nb", "a\tb", "x" * 301):
            with self.assertRaises(SrcsetError):
                srcset.check_alt(bad)
        self.assertEqual(srcset.check_prefix("/images"), "/images/")
        with self.assertRaises(SrcsetError):
            srcset.check_prefix("https://cdn.example/")

    def test_file_names(self):
        sizes = [(480, 300), (800, 500)]
        files, page = srcset.file_names("photo", sizes, ("webp", "jpeg"))
        self.assertEqual([n for _, n, _ in files], ["photo-480w.webp", "photo-800w.webp", "photo-480w.jpg", "photo-800w.jpg"])
        self.assertEqual(page, "photo-srcset.html")
        files, page = srcset.file_names("photo", sizes, ("jpeg",), ["PHOTO-800W.JPG"])
        self.assertEqual(([n for _, n, _ in files], page), (["photo-2-480w.jpg", "photo-2-800w.jpg"], "photo-2-srcset.html"))
        files, page = srcset.file_names("photo", sizes, ("jpeg",), ["photo-srcset.html"])
        self.assertEqual(page, "photo-2-srcset.html")
        files, _ = srcset.file_names("../a/b", sizes, ("jpeg",))
        self.assertTrue(all("/" not in n for _, n, _ in files))

    def test_url_and_parse(self):
        self.assertEqual(srcset.url("", "summer sale, 2026-480w.jpg"), "summer%20sale%2C%202026-480w.jpg")
        self.assertEqual(srcset.url("/img/", "夏.jpg"), "/img/%E5%A4%8F.jpg")
        s = srcset.srcset("", [("a b.jpg", 480), ("c,d.jpg", 800)])
        self.assertEqual([(unquote(u), d) for u, d in srcset.parse_srcset(s)], [("a b.jpg", ["480w"]), ("c,d.jpg", ["800w"])])
        self.assertEqual(srcset.parse_srcset("a.jpg 480w, b.jpg 800w"), [("a.jpg", ["480w"]), ("b.jpg", ["800w"])])
        self.assertEqual(srcset.parse_srcset("a.jpg,b.jpg 2x"), [("a.jpg,b.jpg", ["2x"])])
        self.assertEqual(srcset.parse_srcset("a.jpg, b.jpg 2x"), [("a.jpg", []), ("b.jpg", ["2x"])])
        self.assertEqual(srcset.parse_srcset("a b.jpg 480w")[0], ("a", ["b.jpg", "480w"]))

    def test_snippet(self):
        sizes = [(480, 300), (800, 500)]
        files, _ = srcset.file_names("p", sizes, ("webp", "jpeg"))
        t = srcset.snippet("/i/", files, ("webp", "jpeg"), (800, 500), "100vw", 'a"b<c>&', True)
        tags = Tags(t).tags
        self.assertEqual([n for n, _ in tags], ["picture", "source", "img"])
        src, img = tags[1][1], tags[2][1]
        self.assertEqual(src["type"], "image/webp")
        self.assertEqual(img["src"], "/i/p-800w.jpg")
        self.assertEqual((img["width"], img["height"], img["alt"], img["loading"]), ("800", "500", 'a"b<c>&', "lazy"))
        files, _ = srcset.file_names("p", sizes, ("jpeg",))
        t = srcset.snippet("", files, ("jpeg",), (800, 500), "100vw", "")      # 最初の値は lazy なし
        self.assertEqual([n for n, _ in Tags(t).tags], ["img"])
        self.assertNotIn("loading", t)
        self.assertIn('alt=""', t)

    def test_notes(self):
        n = srcset.notes([2400], 2000, "空")
        self.assertEqual(len(n), 1)
        self.assertIn("2400px は作りません", n[0])
        self.assertEqual(len(srcset.notes([], 2000, "")), 1)
        self.assertEqual(srcset.notes([], 2000, "空"), [])
        self.assertIn("picture", srcset.describe([(480, 300)], ("webp", "jpeg")))
        self.assertIn("JPEG で", srcset.describe([(480, 300)], ("jpeg",)))


if __name__ == "__main__":
    unittest.main()
