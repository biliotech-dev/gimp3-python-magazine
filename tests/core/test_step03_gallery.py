# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-56 Web ギャラリー（GIMP なし）。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import gallery as G

EVIL = '"><img src=x onerror=alert(1)>'


class Gallery(unittest.TestCase):
    def test_sizes_names(self):
        self.assertEqual(G.sizes(4000, 3000, 1600, 400), ((1600, 1200), (400, 300)))
        self.assertEqual(G.sizes(300, 500, 1600, 400), ((300, 500), (240, 400)))   # 大きくしない
        with self.assertRaises(G.GalleryError):
            G.sizes(100, 100, 400, 800)
        self.assertEqual(G.names(3, 9), ("photo-03.jpg", "thumb-03.jpg"))
        self.assertEqual(G.names(7, 120), ("photo-007.jpg", "thumb-007.jpg"))
        self.assertEqual(G.check_range("品質", 85, G.QUALITY), 85)
        for v in (True, 49, 96, 85.0):
            with self.assertRaises(G.GalleryError):
                G.check_range("品質", v, G.QUALITY)

    def test_caption(self):
        self.assertEqual(G.caption("IMG_2026_山田.jpg", 2, "number"), "写真 2")
        self.assertEqual(G.caption("夕焼け.jpg", 1, "filename"), "夕焼け")
        self.assertEqual(G.caption("a\u202egpj.png", 1, "filename"), "agpj")
        self.assertEqual(G.caption("\u200b.png", 4, "filename"), "写真 4")
        with self.assertRaises(G.GalleryError):
            G.caption("a.jpg", 1, "html")

    def test_page_escape(self):
        it = [G.Item("photo-01.jpg", "thumb-01.jpg", 400, 300, EVIL)]
        doc = G.page("<script>x</script>", it)
        self.assertEqual(G.risky(doc), [])
        self.assertIn("&quot;&gt;&lt;img src=x onerror=alert(1)&gt;", doc)
        self.assertIn(G.CSP, doc)
        self.assertEqual(G.tags(doc), ["html", "head", "meta", "title", "link", "body", "h1", "ul", "li", "a", "img", "p"])
        bad = G.naive_page("t", it)
        self.assertEqual(G.risky(bad), ["<img onerror>"])

    def test_risky(self):
        self.assertEqual(G.risky('<a href="javascript:alert(1)">x</a>'), ["<a href=javascript:alert(1)>"])
        self.assertEqual(G.risky('<img src="https://example.com/t.gif">'), ["<img src=https://example.com/t.gif>"])
        self.assertEqual(G.risky("<script src=a.js></script>"), ["<script>"])
        self.assertEqual(G.risky('<a href="photos/photo-01.jpg">'), [])

    def test_dir(self):
        with tempfile.TemporaryDirectory() as d:
            a = G.reserve_dir(d, "gallery")
            b = G.reserve_dir(d, "gallery")
            c = G.reserve_dir(d, "../外")
            self.assertEqual((a.name, b.name, c.parent), ("gallery", "gallery (2)", Path(d).resolve()))
            G.write_new(a / "index.html", "x")
            with self.assertRaises(FileExistsError):
                G.write_new(a / "index.html", "y")


if __name__ == "__main__":
    unittest.main()
