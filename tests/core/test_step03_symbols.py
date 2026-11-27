# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import symbols as S  # noqa: E402


def png(w, h):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00"


def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)


def real_png(w, h):
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def jpeg(w, h):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHH", 17, 8, h, w) + b"\x03" + b"\x00" * 9
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def webp_vp8x(w, h):
    body = b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00" + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


class TestSymbols(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(S.image_size(png(40, 30)), ("PNG", 40, 30))
        self.assertEqual(S.image_size(jpeg(64, 48)), ("JPEG", 64, 48))
        self.assertEqual(S.image_size(webp_vp8x(300, 200)), ("WebP", 300, 200))
        for bad in (b"hello", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"GIF89a" + b"\x00" * 20, b""):
            with self.assertRaises(S.SymbolError):
                S.image_size(bad)
        with self.assertRaises(S.SymbolError):             # 小さなファイルが巨大な画像に化ける
            S.image_size(png(40000, 40000))
        with self.assertRaises(S.SymbolError):
            S.image_size(png(20000, 20000))

    def test_new_part(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "parts"
            base.mkdir()
            (base / "b.png").write_bytes(real_png(10, 10))
            (Path(d) / "outside.png").write_bytes(png(10, 10))
            os.symlink(Path(d) / "outside.png", base / "link.png")
            self.assertEqual(S.new_part(str(base), "b.png"), Path(os.path.realpath(base)) / "b.png")
            for bad in ("", "../outside.png", "/etc/passwd", "sub/b.png", "link.png", "none.png", "b\u202e.png", ".."):
                with self.assertRaises(S.SymbolError, msg=bad):
                    S.new_part(str(base), bad)
            with self.assertRaises(S.SymbolError):
                S.new_part(str(Path(d) / "nofolder"), "b.png")
            (base / "t.png").write_bytes(b"not an image")
            with self.assertRaises(S.SymbolError):
                S.read_part(base / "t.png")
            old = S.MAX_BYTES
            S.MAX_BYTES = 10
            try:
                with self.assertRaises(S.SymbolError):
                    S.read_part(base / "b.png")
            finally:
                S.MAX_BYTES = old
            data, kind, w, h = S.read_part(base / "b.png")
            self.assertEqual((kind, w, h), ("PNG", 10, 10))
            self.assertEqual(len(S.digest(data)), 64)

    def test_group_split_pick(self):
        links = [{"file": "/p/b.png", "image_id": 2, "image_path": "/w/2.xcf", "layer_id": 9, "layer": "x"},
                 {"file": "/p/a.png", "image_id": 1, "image_path": "/w/1.xcf", "layer_id": 5, "layer": "y", "locked": True},
                 {"file": "/p/a.png", "image_id": 1, "image_path": "", "layer_id": 4, "layer": "z", "rasterized": True},
                 {"file": "/p/a.png", "image_id": 3, "image_path": "/w/3.xcf", "layer_id": 7, "layer": "w"}]
        g = S.group_parts(links)
        self.assertEqual([p["file"] for p in g], ["/p/a.png", "/p/b.png"])
        ok, skipped = S.split_uses(g[0]["uses"])
        self.assertEqual([u["layer_id"] for u in ok], [7])
        self.assertEqual(len(skipped), 2)
        self.assertIn("ロック", skipped[1])
        self.assertIn("ラスタライズ", skipped[0])
        self.assertEqual(S.parse_part("２", 2), 1)
        for bad in ("0", "3", "a", "", "1,2"):
            with self.assertRaises(S.SymbolError):
                S.parse_part(bad, 2)
        with self.assertRaises(S.SymbolError):
            S.parse_part("1", 0)
        with self.assertRaises(S.SymbolError):
            S.group_parts(links * 51)

    def test_place_and_record(self):
        self.assertEqual(S.place((50, 40, 40, 30), (80, 20), "corner"), (50, 40, 80, 20))
        self.assertEqual(S.place((50, 40, 40, 30), (80, 20), "center"), (30, 45, 80, 20))
        self.assertEqual(S.place((50, 40, 40, 30), (80, 20), "fit"), (50, 50, 40, 10))
        self.assertEqual(S.place((0, 0, 100, 100), (10, 1000), "fit"), (49, 0, 1, 100))
        with self.assertRaises(S.SymbolError):
            S.place((0, 0, 1, 1), (1, 1), "stretch")
        t = [{"image_id": 1, "image_path": "/w/1.xcf", "layer_id": 5}]
        r = S.record("/p/a.png", "/p/b.png", "aa", "fit", t)
        self.assertEqual(S.mismatch(r, r), [])
        self.assertIn("記録がありません", S.mismatch(None, r)[0])
        self.assertIn("読めません", S.mismatch("{", r)[0])
        r2 = S.record("/p/a.png", "/p/b.png", "bb", "fit", t + [{"image_id": 2, "image_path": "", "layer_id": 6}])
        m = S.mismatch(r, r2)
        self.assertTrue(any("中身" in x for x in m))
        self.assertTrue(any("保存していない画像（ID 2）" in x for x in m))

    def test_whole_file(self):
        good = real_png(12, 8)
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            cases = {"text.png": b"not an image", "zero.png": b"", "random.png": os.urandom(4096),
                     "truncated.png": good[:-20], "trailing.png": good + b"<?php echo 1; ?>",
                     "badcrc.png": good[:-5] + bytes([good[-5] ^ 1]) + good[-4:], "header_only.png": png(12, 8),
                     "jpeg_cut.jpg": jpeg(10, 10)[:-2], "webp_long.webp": webp_vp8x(10, 10) + b"xx"}
            for name, data in cases.items():
                (base / name).write_bytes(data)
                with self.assertRaises(S.SymbolError, msg=name):
                    S.read_part(base / name)
            (base / "good.png").write_bytes(good)
            self.assertEqual(S.read_part(base / "good.png")[1:], ("PNG", 12, 8))
            (base / "ok.jpg").write_bytes(jpeg(10, 10))
            self.assertEqual(S.read_part(base / "ok.jpg")[1:], ("JPEG", 10, 10))
            (base / "ok.webp").write_bytes(webp_vp8x(10, 10))
            self.assertEqual(S.read_part(base / "ok.webp")[1:], ("WebP", 10, 10))

    def test_verify_link(self):
        self.assertEqual(S.verify_link("/p/b.png", (10, 20), "/p/b.png", (10, 20)), [])
        bad = S.verify_link("/p/b.png", (64, 64), "/p/b.png", (10, 20))
        self.assertEqual(len(bad), 1)
        self.assertIn("10×20", bad[0])
        self.assertEqual(len(S.verify_link(None, (64, 64), "/p/b.png", (10, 20))), 2)

    def test_sample_and_back(self):
        d = bytearray(real_png(10, 10))
        d[d.index(b"IDAT") + 3] = 0xAB                    # チャンクの名前までこわれた
        with self.assertRaises(S.SymbolError) as cm:
            S.check_whole(bytes(d), "PNG")
        self.assertIn("0x494441ab", str(cm.exception))
        self.assertEqual(S.sample_rows(0), [])
        self.assertEqual(S.sample_rows(3), [0, 1, 2])
        r = S.sample_rows(15)
        self.assertEqual((r[0], r[-1], len(r)), (0, 14, 8))
        self.assertEqual(len(S.sample_rows(10000)), 8)
        self.assertTrue(S.same_pixels(b"\x10\x20", b"\x11\x22"))
        self.assertFalse(S.same_pixels(b"\x10\x20", b"\x10\x23"))
        self.assertFalse(S.same_pixels(b"\x10", b"\x10\x20"))
        box = (0, 0, 20, 15)
        self.assertEqual(S.verify_back("/p/a.png", box, "/p/a.png", box, True), [])
        bad = S.verify_back("/p/a.png", (0, 0, 20, 16), "/p/a.png", box, True)
        self.assertEqual(len(bad), 1)
        self.assertIn("20×16", bad[0])
        self.assertEqual(len(S.verify_back("/p/b.png", (1, 0, 41, 30), "/p/a.png", box, False)), 4)
        placed = S.verify_back("/p/a.png", box, "/p/a.png", box, True, False)
        self.assertEqual(len(placed), 1)
        self.assertIn("置き直したあとの画素", placed[0])
        self.assertEqual(len(S.verify_back("/p/a.png", box, "/p/a.png", box, False, False)), 1)   # もとのファイルが変わったほうを出す

    def test_swap_and_fifo(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "parts"
            base.mkdir()
            (base / "b.png").write_bytes(real_png(10, 10))
            (Path(d) / "other.png").write_bytes(real_png(70, 10))
            p = S.new_part(str(base), "b.png")
            os.remove(p)                                    # 名前を確かめたあとで、リンクに入れかえる
            os.symlink(Path(d) / "other.png", p)
            with self.assertRaises(S.SymbolError) as c:
                S.read_part(p)
            self.assertIn("開けません", str(c.exception))
            os.mkfifo(base / "pipe.png")
            with self.assertRaises(S.SymbolError) as c:
                S.new_part(str(base), "pipe.png")
            self.assertIn("ふつうのファイルではありません", str(c.exception))
            with self.assertRaises(S.SymbolError) as c:         # 確かめたあとで FIFO に入れかえられても、止まらずに断る
                S.read_part(base / "pipe.png")
            self.assertIn("ふつうのファイルではありません", str(c.exception))


if __name__ == "__main__":
    unittest.main()
