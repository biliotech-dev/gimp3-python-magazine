# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-40 写真コラージュ（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import collage as C  # noqa: E402
from gpm_core import export  # noqa: E402


def exif_jpeg(v, big=False, tag=0x0112, typ=3):
    """EXIF の向き v だけを持つ JPEG の頭（画素のデータはない。向きを読むところだけを試す）。"""
    e = "big" if big else "little"
    tiff = (b"MM\x00*" if big else b"II*\x00") + (8).to_bytes(4, e) + (1).to_bytes(2, e) + \
        tag.to_bytes(2, e) + typ.to_bytes(2, e) + (1).to_bytes(4, e) + v.to_bytes(2, e) + b"\x00\x00" + (0).to_bytes(4, e)
    seg = b"Exif\x00\x00" + tiff
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + \
        b"\xff\xe1" + (len(seg) + 2).to_bytes(2, "big") + seg + b"\xff\xd9"


class TestCollage(unittest.TestCase):
    def test_cells_even_gaps(self):
        for t in C.TEMPLATES:
            for w, h, gap, m in ((1080, 1080, 12, 24), (1000, 701, 7, 0), (999, 333, 0, 5), (1200, 628, 16, 16)):
                b = C.cells(t, w, h, gap, m)
                self.assertEqual(len(b), len(C.TEMPLATES[t][2]))
                g = C.gaps_of(b, w, h)
                self.assertEqual(g["outer"], [m] * 4, (t, w, h))
                if len(b) > 1:
                    self.assertEqual(g["inner"], [gap], (t, w, h))
                widths = sorted({bw for _, _, bw, _ in b})
                self.assertTrue(all(x >= C.MIN_CELL for x in widths))

    def test_cells_refuse(self):
        for args in (("hex", 1080, 1080, 12, 24), ("grid4", 40, 1080, 12, 24), ("grid4", 1080, 1080, -1, 24),
                     ("grid4", 1080, 1080, 12, 401), ("grid4", 200, 200, 150, 0), ("grid4", 1080, 1080, 1.5, 0),
                     ("grid4", 1080, 1080, True, 0), ("grid4", 10001, 100, 0, 0)):
            with self.assertRaises(C.CollageError, msg=args):
                C.cells(*args)

    def test_place_and_assign(self):
        self.assertEqual(C.place(400, 100, (0, 0, 200, 200), "cover"), (-300, 0, 800, 200))
        self.assertEqual(C.place(400, 100, (0, 0, 200, 200), "contain"), (0, 75, 200, 50))
        self.assertEqual(C.place(300, 200, (10, 10, 100, 100), "cover"), (-15, 10, 150, 100))
        for pw, ph in ((333, 777), (1, 1000), (5000, 3), (640, 480)):
            x, y, w, h = C.place(pw, ph, (5, 7, 311, 209), "cover")
            self.assertTrue(w >= 311 and h >= 209 and x <= 5 and y <= 7 and x + w >= 316 and y + h >= 216)
            x, y, w, h = C.place(pw, ph, (5, 7, 311, 209), "contain")
            self.assertTrue(w <= 311 and h <= 209 and x >= 5 and y >= 7)
        with self.assertRaises(C.CollageError):
            C.place(0, 10, (0, 0, 10, 10), "cover")
        with self.assertRaises(C.CollageError):
            C.place(10, 10, (0, 0, 10, 10), "stretch")
        self.assertEqual(C.assign(["a", "b"], 4), (["a", "b"], [], 2))
        self.assertEqual(C.assign(list("abcdef"), 3), (["a", "b", "c"], ["d", "e", "f"], 0))

    def test_orientation_and_size(self):
        for v in range(1, 9):
            self.assertEqual(C.jpeg_orientation(exif_jpeg(v)), v)
            self.assertEqual(C.jpeg_orientation(exif_jpeg(v, big=True)), v)
        self.assertEqual(C.jpeg_orientation(exif_jpeg(9)), 1)
        self.assertEqual(C.jpeg_orientation(exif_jpeg(6, tag=0x0110)), 1)
        self.assertEqual(C.jpeg_orientation(exif_jpeg(6, typ=4)), 1)
        self.assertEqual(C.jpeg_orientation(b"\x89PNG\r\n\x1a\n"), 1)
        self.assertEqual(C.jpeg_orientation(exif_jpeg(6)[:30]), 1)          # 途中で切れた
        self.assertEqual(C.jpeg_orientation(b"\xff\xd8\xff\xe1\x00\x00"), 1)
        self.assertTrue(C.size_ok((300, 200), (300, 200), 1))
        self.assertTrue(C.size_ok((200, 300), (300, 200), 6))
        self.assertTrue(C.size_ok((300, 200), (300, 200), 6))
        self.assertFalse(C.size_ok((200, 300), (300, 200), 1))
        self.assertFalse(C.size_ok((200, 300), (300, 200), 3))
        self.assertFalse(C.size_ok((201, 300), (300, 200), 8))

    def test_total_pixels(self):
        self.assertEqual(C.check_total([(5000, 5000)] * 4), 100_000_000)
        with self.assertRaises(C.CollageError) as cm:
            C.check_total([(5000, 5000)] * 4 + [(1, 1)])
        self.assertIn("100,000,001", str(cm.exception))
        self.assertEqual(C.check_total([]), 0)

    def test_natural_key_safe(self):
        names = ["img10.png", "img2.png", "1²2.png", "１０.png", "９.png", "a" + "9" * 5000 + ".png", "a7.png", "img007.png"]
        got = sorted(names, key=export.natural_key)
        self.assertEqual(got.index("９.png") < got.index("１０.png"), True)
        self.assertEqual(got.index("img2.png") < got.index("img007.png") < got.index("img10.png"), True)
        self.assertLess(got.index("a7.png"), got.index("a" + "9" * 5000 + ".png"))
        self.assertEqual(export.natural_key("1²2.png")[1], (1, "1"))


if __name__ == "__main__":
    unittest.main()
