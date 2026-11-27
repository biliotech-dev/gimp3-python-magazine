# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import struct
import sys
import tempfile
import tracemalloc
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import framefit as F  # noqa: E402
from gpm_core import imageinfo as I  # noqa: E402


class TestFramefit(unittest.TestCase):
    def test_cover(self):
        w, h, x, y, s = F.fit(640, 480, 300, 300, "cover")
        self.assertEqual((w, h), (400, 300))
        self.assertEqual((x, y), (-50, 0))
        self.assertEqual(F.gap(w, h, 300, 300), (0, 0))

    def test_contain(self):
        w, h, x, y, s = F.fit(640, 480, 300, 300, "contain")
        self.assertEqual((w, h), (300, 225))
        self.assertEqual((x, y), (0, 37))
        self.assertEqual(F.gap(w, h, 300, 300), (0, 75))

    def test_cover_never_short(self):
        for sw, sh, bw, bh in ((333, 777, 101, 99), (1000, 3, 7, 999), (17, 13, 1000, 999)):
            if min(sw, sh) < F.MIN_SIDE:
                continue
            w, h, *_ = F.fit(sw, sh, bw, bh, "cover")
            self.assertGreaterEqual(w, bw)
            self.assertGreaterEqual(h, bh)

    def test_upscale_note(self):
        self.assertIsNone(F.upscale_note(0.5))
        self.assertIsNone(F.upscale_note(1.0))
        self.assertIn("3.75 倍", F.upscale_note(3.75))

    def test_checks(self):
        with self.assertRaises(F.FrameError):
            F.fit(3, 100, 100, 100)
        with self.assertRaises(F.FrameError):
            F.fit(100, 100, 100, 100, "stretch")
        with self.assertRaises(F.FrameError):
            F.fit(4, 30000, 30000, 30000)

    def test_describe(self):
        self.assertEqual(F.describe("空", "cover", (640, 480), (400, 300), (300, 300)),
                         "「空」（640×480）を、枠 300×300 に「うめる」ではめました（400×300）")



def png(w, h, depth=1, color=0, body=b""):
    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, color, 0, 0, 0)) + body


def jpeg(w, h):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def riff(*chunks):
    body = b"WEBP" + b"".join(k + struct.pack("<I", len(d)) + d + (b"\x00" if len(d) & 1 else b"") for k, d in chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def webp_vp8x(w, h, frames=0):
    vp8x = b"\x02\x00\x00\x00" + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    return riff((b"VP8X", vp8x), *[(b"ANMF", b"\x00" * 16) for _ in range(frames)])


def gif(w, h, frames):
    out = b"GIF89a" + struct.pack("<HHBBB", w, h, 0, 0, 0)
    for (x, y, fw, fh) in frames:
        out += b"," + struct.pack("<HHHHB", x, y, fw, fh, 0) + b"\x02" + b"\x02\x4c\x01\x00"
    return out + b";"


def tiff(pages, loop=False):
    """リトルエンディアンの TIFF。pages は [(w, h), ...]。IFD は 2 項目（幅・高さ）だけ。"""
    out = bytearray(b"II*\x00" + struct.pack("<I", 8))
    for i, (w, h) in enumerate(pages):
        start = len(out)
        nxt = start + 2 + 24 + 4
        if i == len(pages) - 1:
            nxt = 8 if loop else 0
        out += struct.pack("<H", 2) + struct.pack("<HHII", 256, 4, 1, w) + struct.pack("<HHII", 257, 4, 1, h)
        out += struct.pack("<I", nxt)
    return bytes(out)


class TestCheckSource(unittest.TestCase):
    """GIMP が読みこむ前に、見出しだけで縦横を確かめる（step03l の判断 1）。"""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.n = 0

    def tearDown(self):
        self.dir.cleanup()

    def file(self, data, suffix=".png"):
        self.n += 1
        p = Path(self.dir.name) / f"f{self.n}{suffix}"
        p.write_bytes(data)
        return p

    def test_ok_formats(self):
        for data, suf, want in ((png(640, 480, 8, 2), ".png", (640, 480, 1)),
                                (jpeg(800, 600), ".jpg", (800, 600, 1)),
                                (webp_vp8x(500, 400), ".webp", (500, 400, 1)),
                                (webp_vp8x(500, 400, 3), ".webp", (500, 400, 3)),
                                (gif(120, 90, [(0, 0, 120, 90), (10, 10, 50, 50)]), ".gif", (120, 90, 2)),
                                (tiff([(300, 200), (300, 200), (300, 200)]), ".tif", (300, 200, 3))):
            fi = F.check_source(self.file(data, suf))
            self.assertEqual((fi.width, fi.height, fi.frames), want, suf)

    def test_bombs_refused_before_reading(self):
        # 40000×40000 と 30000×30000 の白黒 PNG：中身はとても小さいが、縦横は大きい
        for side in (40000, 30000):
            row = b"\x00" + b"\x00" * (side // 8)
            body = zlib.compress(row * 64)                         # 先頭の 64 行だけ（見出しより後は読まれない）
            p = self.file(png(side, side, 1, 0, struct.pack(">I", len(body)) + b"IDAT" + body + b"\x00" * 4))
            tracemalloc.start()
            with self.assertRaises(F.FrameError) as cm:
                F.check_source(p)
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            self.assertIn("GIMP で開く前に断りました", str(cm.exception))
            self.assertIn(f"{side}×{side}", str(cm.exception))
            self.assertLess(peak, 1_000_000)                       # 1MB より少ないメモリで断る

    def test_many_frames_add_up(self):
        p = self.file(webp_vp8x(8000, 8000, 3), ".webp")             # 1 コマは 6400 万画素、3 コマで 1 億 9200 万
        with self.assertRaises(F.FrameError) as cm:
            F.check_source(p)
        self.assertIn("3 コマ", str(cm.exception))
        with self.assertRaises(F.FrameError):
            F.check_source(self.file(tiff([(8000, 8000), (8000, 8000)]), ".tif"))
        with self.assertRaises(F.FrameError):                        # GIF のコマが画面より大きいときも、コマで数える
            F.check_source(self.file(gif(100, 100, [(0, 0, 20000, 20000)]), ".gif"))

    def test_unknown_or_broken_refused(self):
        bad = ((b"not an image", ".png"),                            # 中身が文字
               (png(640, 480)[:20], ".png"),                         # IHDR が切れている
               (b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0eIHDR" + b"\x00" * 40, ".png"),   # IHDR の長さがおかしい
               (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00", ".jpg"),          # SOF がない
               (riff((b"VP8 ", b"\x00" * 20)), ".webp"),               # VP8 の印がない
               (gif(100, 100, []), ".gif"),                           # コマがない
               (tiff([(300, 200), (300, 200)], loop=True), ".tif"),  # ページのつながりが輪
               (tiff([(300, 200)] * 70), ".tif"),                    # ページが多すぎる
               (b"II+\x00" + b"\x00" * 60, ".tif"))                   # BigTIFF（読まない）
        for data, suf in bad:
            with self.assertRaises(F.FrameError, msg=repr(data[:16])) as cm:
                F.check_source(self.file(data, suf))
            self.assertIn("画像として読めませんでした", str(cm.exception))

    def test_truncated_png_message(self):
        # 20 バイトで切れた PNG：Python の英語の文ではなく、日本語で（step03m C1）
        for n in (12, 20, 30):
            with self.assertRaises(F.FrameError) as cm:
                F.check_source(self.file(png(640, 480)[:n], ".png"))
            self.assertIn("画像として読めませんでした", str(cm.exception))
            self.assertNotIn("unpack", str(cm.exception))
        with self.assertRaises(F.FrameError) as cm:
            F.check_source(self.file(png(640, 480)[:20], ".png"))
        self.assertIn("途中で切れています", str(cm.exception))

    def test_byte_budget(self):
        # 1 億画素でも、16 ビット RGBA は約 800MB になるので断る。8 ビット RGBA（400MB）は通す
        def bomb(w, h, depth, color):
            return self.file(png(w, h, depth, color), ".png")
        fi = F.check_source(bomb(10000, 10000, 8, 6))
        self.assertEqual(fi.pixels, 100_000_000)
        for depth, color, label, mb in ((16, 6, "16 ビット RGBA", "800MB"), (16, 2, "16 ビット RGB", "600MB")):
            with self.assertRaises(F.FrameError) as cm:
                F.check_source(bomb(10000, 10000, depth, color))
            self.assertIn(label, str(cm.exception))
            self.assertIn(mb, str(cm.exception))
            self.assertIn("512MiB まで", str(cm.exception))
        F.check_source(bomb(8192, 8192, 16, 6))                       # ちょうど 512MiB は通す
        with self.assertRaises(F.FrameError):
            F.check_source(bomb(8192, 8193, 16, 6))
        sof12 = b"\xff\xd8" + b"\xff\xc0" + struct.pack(">HBHHB", 17, 12, 10000, 10000, 3) + b"\x01\x11\x00" * 3 + b"\xff\xd9"
        with self.assertRaises(F.FrameError) as cm:                  # 12 ビットの JPEG（3 成分）：600MB
            F.check_source(self.file(sof12, ".jpg"))
        self.assertIn("16 ビット RGB", str(cm.exception))
        F.check_source(self.file(jpeg(10000, 10000), ".jpg"))           # 8 ビットのグレー：100MB
        t = bytearray(b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 4))
        for tag, val in ((256, 9000), (257, 9000), (258, 16), (277, 4)):
            t += struct.pack("<HHI", tag, 3, 1) + struct.pack("<HH", val, 0)
        t += struct.pack("<I", 0)
        with self.assertRaises(F.FrameError) as cm:                  # TIFF の 16 ビット 4 チャンネル：約 648MB
            F.check_source(self.file(bytes(t), ".tif"))
        self.assertIn("16 ビット RGBA", str(cm.exception))


    def test_tiff_pages_counted_one_by_one(self):
        """K3：TIFF は 1 ページ目の値で全部を見積もらず、ページごとに数えて足す。"""
        def page(w, h, bits, spp, last):
            return (struct.pack("<H", 4) + b"".join(struct.pack("<HHI", t, 3, 1) + struct.pack("<HH", v, 0)
                    for t, v in ((256, w), (257, h), (258, bits), (277, spp))))
        t = bytearray(b"II*\x00" + struct.pack("<I", 8))
        t += page(100, 100, 8, 1, False) + struct.pack("<I", 8 + 2 + 48 + 4)
        t += page(9000, 9000, 16, 4, True) + struct.pack("<I", 0)
        path = self.file(bytes(t), ".tif")
        self.assertEqual(I.estimate_bytes(path), 100 * 100 + 9000 * 9000 * 8)
        self.assertEqual(I.read_layout(path).bytes_per_pixel, 1)          # 1 ページ目だけなら 81MB に見える
        with self.assertRaises(F.FrameError) as cm:
            F.check_source(path)
        self.assertIn("・2 ページ、ページごとに数えて約 648MB", str(cm.exception))

    def test_palette_label(self):
        """K4：色の表の PNG と GIF は「グレー＋透明」ではなく「色の表」と書く（数は 2 チャンネルのまま）。"""
        lay = I.read_layout(self.file(png(100, 100, 8, 3), ".png"))
        self.assertEqual((lay.channels, lay.label()), (2, "8 ビット 色の表"))
        self.assertEqual(I.read_layout(self.file(gif(10, 10, [(0, 0, 10, 10)]), ".gif")).label(), "8 ビット 色の表")
        self.assertEqual(I.read_layout(self.file(png(100, 100, 8, 4), ".png")).label(), "8 ビット グレー＋透明")


if __name__ == "__main__":
    unittest.main()
