# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-14 スマートオブジェクト風の差し替え（core.mockup）の単体テスト。GIMP なしで動く。"""
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import mockup as M


def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)


def png_bytes(w, h, frames=0):
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * w for _ in range(h))
    actl = chunk(b"acTL", struct.pack(">II", frames, 0)) if frames else b""
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + actl + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def webp_bytes(w, h, flags=0, extra=b""):
    """VP8X のキャンバスだけの WebP（中身の絵はない。先頭の確かめ用）。"""
    vp8x = b"VP8X" + struct.pack("<I", 10) + bytes([flags, 0, 0, 0]) + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    body = b"WEBP" + vp8x + extra
    return b"RIFF" + struct.pack("<I", len(body)) + body


class Folders(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.base = Path(self.t.name)
        (self.base / "in").mkdir()
        (self.base / "out").mkdir()

    def tearDown(self):
        self.t.cleanup()

    def test_out_must_be_outside(self):
        (self.base / "in" / "sub").mkdir()
        for dst in (self.base / "in", self.base / "in" / "sub"):
            with self.assertRaisesRegex(M.MockupError, "外に"):
                M.check_folders(self.base / "in", dst)
        with self.assertRaisesRegex(M.MockupError, "外に"):
            M.check_folders(self.base / "in" / "sub", self.base / "in")
        self.assertEqual(M.check_folders(self.base / "in", self.base / "out")[1], (self.base / "out").resolve())

    def test_list_designs(self):
        d = self.base / "in"
        (d / "b.png").write_bytes(png_bytes(40, 20))
        (d / "a.png").write_bytes(png_bytes(10, 10))
        (d / "note.txt").write_text("not an image")
        (d / "fake.png").write_text("<svg></svg>")
        (d / ".hidden.png").write_bytes(png_bytes(5, 5))
        (d / "huge.png").write_bytes(png_bytes(1, 1)[:16] + struct.pack(">II", 6000, 6000) + png_bytes(1, 1)[24:])
        secret = self.base / "secret.png"
        secret.write_bytes(png_bytes(3, 3))
        if hasattr(os, "symlink"):
            try:
                os.symlink(secret, d / "link.png")
            except OSError:
                pass
        ok, skipped = M.list_designs(d)
        self.assertEqual([(p.name, i.width, i.height) for p, i, _k in ok], [("a.png", 10, 10), ("b.png", 40, 20)])
        reasons = dict(skipped)
        self.assertIn("画像のファイルではありません", reasons["note.txt"])
        self.assertIn("画像のファイルではありません", reasons["fake.png"])
        self.assertIn("上限", reasons["huge.png"])
        if (d / "link.png").is_symlink():
            self.assertIn("リンク", reasons["link.png"])

    def test_animated_are_refused(self):
        d = self.base / "in"
        anim_chunk = b"ANIM" + struct.pack("<I", 6) + bytes(6)
        (d / "still.png").write_bytes(png_bytes(4, 4))
        (d / "moving.png").write_bytes(png_bytes(4, 4, frames=40))
        (d / "still.webp").write_bytes(webp_bytes(2000, 2000))
        (d / "flag.webp").write_bytes(webp_bytes(2000, 2000, flags=0x02))
        (d / "anim.webp").write_bytes(webp_bytes(2000, 2000, extra=anim_chunk))
        ok, skipped = M.list_designs(d)
        self.assertEqual(sorted(p.name for p, _i, _k in ok), ["still.png", "still.webp"])
        reasons = dict(skipped)
        self.assertIn("動く PNG", reasons["moving.png"])
        self.assertIn("動く WebP", reasons["flag.webp"])
        self.assertIn("動く WebP", reasons["anim.webp"])
        self.assertEqual(M.animation(d / "still.png"), "")

    def test_padded_chunks_are_refused(self):
        """IHDR と acTL のあいだに、空の知らないチャンクを 1 万個より多くはさんだ PNG（審査で見つかった抜け道）。"""
        d = self.base / "in"
        pad = chunk(b"prVt", b"") * (M.MAX_CHUNKS + 1)
        sig, rest = png_bytes(4, 4, frames=40)[:33], png_bytes(4, 4, frames=40)[33:]   # 8 + IHDR(25) のあと
        (d / "padded.png").write_bytes(sig + pad + rest)
        still = png_bytes(4, 4)
        (d / "padded-still.png").write_bytes(still[:33] + pad + still[33:])
        (d / "cut.png").write_bytes(still[:33])                    # IDAT の前で切れている
        (d / "ok.png").write_bytes(still[:33] + chunk(b"prVt", b"") * 100 + still[33:])
        self.assertEqual(M.animation(d / "padded.png"), M.UNSURE)
        anim = b"ANIM" + struct.pack("<I", 6) + bytes(6)
        (d / "padded.webp").write_bytes(webp_bytes(4, 4, extra=(b"prVt" + bytes(4)) * M.MAX_CHUNKS + anim))
        self.assertEqual(M.animation(d / "padded.webp"), M.UNSURE)   # VP8X の印はなく、ANIM を 1 万個より後ろに置いた
        ok, skipped = M.list_designs(d)
        self.assertEqual([p.name for p, _i, _k in ok], ["ok.png"])
        reasons = dict(skipped)
        for n in ("padded.png", "padded-still.png", "cut.png", "padded.webp"):
            self.assertIn("確かめきれません", reasons[n], n)

    def test_too_many(self):
        for i in range(M.MAX_FILES + 1):
            (self.base / "in" / f"{i:03d}.png").write_bytes(png_bytes(2, 2))
        with self.assertRaisesRegex(M.MockupError, "多すぎ"):
            M.list_designs(self.base / "in")


class Names(unittest.TestCase):
    def test_output_name(self):
        self.assertEqual(M.output_name("tshirt.xcf", Path("logo-01.png"), ".png"), "tshirt-logo-01.png")
        self.assertNotIn("/", M.output_name("../../x.xcf", Path("../../a.png"), ".png"))

    def test_box_quad(self):
        self.assertEqual(M.box_quad(10, 20, 30, 40), [(10, 20), (40, 20), (40, 60), (10, 60)])


class Replaced(unittest.TestCase):
    def test_check_replaced(self):
        M.check_replaced(Path("/a/b.png"), "/a/b.png", (10, 20), (10, 20))
        with self.assertRaisesRegex(M.MockupError, "リンク先が変わっていません"):
            M.check_replaced(Path("/a/b.png"), "/a/old.png", (10, 20), (10, 20))
        with self.assertRaisesRegex(M.MockupError, "400×400 のまま"):
            M.check_replaced(Path("/a/b.png"), "/a/b.png", (10, 20), (400, 400))

    def test_swapped_after_check(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            design, outside = d / "a.png", d / "secret.png"
            design.write_bytes(png_bytes(3, 3))
            outside.write_bytes(png_bytes(3, 3))
            key = M.file_key(design)
            M.check_replaced(design, str(design), (3, 3), (3, 3), key)
            design.unlink()
            os.symlink(outside, design)                 # 確かめたあとに、外のファイルへのリンクに差しかえる
            with self.assertRaisesRegex(M.MockupError, "別のファイルやリンク"):
                M.check_replaced(design, str(design), (3, 3), (3, 3), key)


if __name__ == "__main__":
    unittest.main()
