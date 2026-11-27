# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import assetname as A  # noqa: E402
from gpm_core.safety import UnsafePathError  # noqa: E402


def one(tok):
    return A.parse_token(tok)


class TestAssetName(unittest.TestCase):
    def test_adobe_example(self):
        # Adobe のヘルプの例：「120% Delicious.jpg, 42% Delicious.png24, 100x100 Delicious_2.jpg90%, 250% Delicious.gif」
        got, probs = A.plan([("L", "120% Delicious.jpg, 42% Delicious.png24, 100x100 Delicious_2.jpg90%, 250% Delicious.gif")])
        self.assertEqual([(a.relpath, a.fmt, a.bits, a.quality, a.scale) for _, a in got],
                         [("Delicious.jpg", "jpeg", 24, 90, 1.2), ("Delicious.png", "png", 24, 0, 0.42),
                          ("Delicious_2.jpg", "jpeg", 24, 90, None)])
        self.assertEqual(len(probs), 1)
        self.assertIn("GIF には書き出しません", probs[0])

    def test_quality_and_bits(self):
        self.assertEqual(one("Logo.jpg5")[0].quality, 50)
        self.assertEqual(one("Hero.jpg80%")[0].quality, 80)
        self.assertEqual(one("Icon.png8")[0].bits, 8)
        self.assertEqual(one("Logo.png")[0].bits, 32)
        for bad in ("Hero.jpg11", "Hero.jpg0%", "x.png16", "x.png50%"):
            self.assertIsNotNone(one(bad)[1], bad)

    def test_sizes(self):
        a = one("100x? Logo.png")[0]
        self.assertEqual(A.target_size(a, 200, 100)[:2], (100, 50))
        a = one("?x60 Banner.jpg")[0]
        self.assertEqual(A.target_size(a, 200, 100)[:2], (120, 60))
        a = one("4in x 3in Photo.jpg")[0]
        self.assertEqual(A.target_size(a, 400, 300, 300.0), (1200, 900, None))
        a = one("10cm x 5cm Card.png")[0]
        self.assertEqual(A.target_size(a, 200, 100, 254.0)[:2], (1000, 500))
        tw, th, note = A.target_size(one("100x100 Thumb.png")[0], 200, 100)
        self.assertEqual((tw, th), (100, 100))
        self.assertIn("縦横の比が変わります", note)
        with self.assertRaises(ValueError):
            A.target_size(one("1000% big.png")[0], 2000, 1000)

    def test_invalid_size_syntax(self):
        # Adobe のヘルプの「正しくない書き方」の表
        for bad in ("100x100foo.png", "80x100 60% foo.png", "50% 80x100 foo.png", "20in cm x50cm foo.png",
                    "30nm x20 nano.png", "?x? a.png"):
            self.assertIsNotNone(one(bad)[1], bad)
        for ok in ("80 x 100px foo.png", "4in x100 foo.png", "90mm x120cm foo.png", "2024 xmas.png"):
            self.assertIsNone(one(ok)[1], ok)

    def test_folders_and_bad_names(self):
        a = one("thumbnails/50% Photo.png")[0]
        self.assertEqual((a.folder, a.stem, a.scale), (("thumbnails",), "Photo", 0.5))
        for bad in ("../evil.png", "a/../../x.png", "/etc/x.png", "a//b.png", "a:b.png", "a*b.png",
                    "a\\b.png", "a/b/c/d/e.png", "con\u202egnp.png"):
            self.assertIsNotNone(one(bad)[1], bad)

    def test_skip_without_extension_and_duplicates(self):
        got, probs = A.plan([("上", "100% Delicious, 42% Layer 1.png"), ("下", "LAYER 1.png + other.jpg")])
        self.assertEqual([a.relpath for _, a in got], ["Layer 1.png", "other.jpg"])
        self.assertEqual(len(probs), 1)
        self.assertIn("同じ名前", probs[0])

    def test_limits(self):
        got, probs = A.plan([(f"L{i}", f"a{i}.png") for i in range(A.MAX_ASSETS + 5)])
        self.assertEqual(len(got), A.MAX_ASSETS)
        self.assertIn("200 個まで", probs[-1])
        got, probs = A.plan([("長い", "x" * (A.MAX_NAME + 1) + ".png")])
        self.assertEqual(got, [])

    def test_folders_on_disk(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                A.assets_folder(None)
            xcf = Path(d) / "banner.xcf"
            xcf.write_bytes(b"x")
            base = A.assets_folder(xcf)
            self.assertEqual(base.name, "banner-assets")
            self.assertEqual(A.subfolder(base, ("icons", "@2x")), base / "icons" / "@2x")
            os.symlink(d, base / "out")
            with self.assertRaises(UnsafePathError):
                A.subfolder(base, ("out",))
            (base / "file").write_text("x")
            with self.assertRaises(UnsafePathError):
                A.subfolder(base, ("file", "x"))
            other = Path(d) / "b.xcf"
            os.symlink(d, Path(d) / "b-assets")
            with self.assertRaises(UnsafePathError):
                A.assets_folder(other)

    def test_half_understood_names_are_refused(self):
        # 拡張子はあるのに読みきれない書き方は、ファイルの名前にせず理由を出す（step03m C2）
        for tok, want in [("100x100 Layer.jpg-90%", "「-」は読みません"), ("foo.jpg-5", "「-」は読みません"),
                          ("photo.png backup", "書き方が分かりません"), ("a.jpg.bak", "書き方が分かりません"),
                          ("1080 x icon.png", "幅と高さの両方"), ("1080x icon.png", "幅と高さの両方"),
                          ("10cm x icon.png", "幅と高さの両方")]:
            a, why = one(tok)
            self.assertIsNone(a, tok)
            self.assertIn(want, why or "", tok)
        for tok in ("写真のメモ", "v1.2 final", "logo.pngx", "README"):
            self.assertEqual(one(tok), (None, None), tok)
        self.assertEqual(one("2024 xmas.png")[0].stem, "2024 xmas")
        self.assertEqual(one("1080x? icon.png")[0].width, (1080.0, "px"))
        got, probs = A.plan([("写真", "100x100 Layer.jpg-90%, photo.png")])
        self.assertEqual([a.relpath for _, a in got], ["photo.png"])
        self.assertEqual(probs, ["レイヤー「写真」の「100x100 Layer.jpg-90%」：拡張子のすぐあとの「-」は読みません（品質は「jpg90%」のように「-」をつけずに書いてください）"])

    def test_absolute_path_reason(self):
        # 深い絶対パスでも、理由は「/ で始まる」（step03m C3）
        for tok in ("/x.png", "/tmp/a/b/c.png", "/tmp/a/b/c/d/e.png"):
            self.assertIn("「/」で始まる名前は使えません", one(tok)[1], tok)
        self.assertIn("3 段まで", one("a/b/c/d/e.png")[1])

    def test_remove_empty_tree_checks_first(self):
        """K5：深いところが空でも、ほかの場所にファイルがあれば、何も消さない。"""
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "x-assets"
            (base / "a" / "deep").mkdir(parents=True)
            (base / "z").mkdir()
            (base / "z" / "f.png").write_bytes(b"x")
            self.assertFalse(A.remove_empty_tree(base))
            self.assertTrue((base / "a" / "deep").is_dir())          # 消しかけにしない

    def test_remove_empty_tree(self):
        # 1 個も書けなかったときは、この回で作った空のフォルダを消す。ファイルがあれば消さない（step03m C6）
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "a-assets"
            (base / "icons" / "@2x").mkdir(parents=True)
            self.assertTrue(A.remove_empty_tree(base))
            self.assertFalse(base.exists())
            (base / "icons").mkdir(parents=True)
            (base / "icons" / "keep.png").write_bytes(b"x")
            self.assertFalse(A.remove_empty_tree(base))
            self.assertTrue((base / "icons" / "keep.png").exists())
            other = Path(d) / "other"
            other.mkdir()
            (other / "x.png").write_bytes(b"x")
            lnk = Path(d) / "b-assets"
            lnk.mkdir()
            os.symlink(other, lnk / "out")
            self.assertFalse(A.remove_empty_tree(lnk))
            self.assertTrue((other / "x.png").exists())
            os.symlink(other, Path(d) / "link-assets")
            self.assertFalse(A.remove_empty_tree(Path(d) / "link-assets"))
            self.assertTrue(other.exists())


if __name__ == "__main__":
    unittest.main()
