# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-54 アクリルキーホルダーの白版とカットライン（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import acrylic as A
from gpm_core.safety import ImageTooLargeError


def canvas(w, h, shapes):
    """shapes：(判定の関数, アルファ) の並び。先に当たったものの色をぬる。"""
    px = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            for f, a in shapes:
                if f(x, y):
                    px[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes((200, 60, 60, a))
                    break
    return bytes(px)


def circle(cx, cy, r):
    return lambda x, y: (x - cx) ** 2 + (y - cy) ** 2 < r * r


def ring(cx, cy, r0, r1):
    return lambda x, y: r0 * r0 < (x - cx) ** 2 + (y - cy) ** 2 < r1 * r1


class Acrylic(unittest.TestCase):
    def test_mask(self):
        px = canvas(4, 2, [(lambda x, y: x == 0, 255), (lambda x, y: x == 1, 127), (lambda x, y: x == 2, 128)])
        rows = A.mask(px, 4, 2)
        self.assertEqual(rows, [0b101, 0b101])
        self.assertEqual(A.count(A.mask(px, 4, 2, alpha_min=1)), 6)
        self.assertEqual(A.soft_count(px), 2)
        self.assertEqual(A.to_alpha([0b101], 4), b"\xff\x00\xff\x00")
        with self.assertRaises(A.AcrylicError):
            A.mask(px[:-4], 4, 2)

    def test_dilate_erode(self):
        rows = [0] * 9
        rows[4] = 1 << 4
        self.assertEqual(A.count(A.dilate(rows, 9, 2)), 13)          # 半径 2 の円
        sq = [0b11111 << 2 if 2 <= y < 7 else 0 for y in range(9)]
        self.assertEqual(A.count(A.erode(sq, 9, 1)), 9)              # 5×5 → 3×3
        self.assertEqual(A.dilate(sq, 9, 0), sq)

    def test_holes_pieces(self):
        w = h = 40
        donut = A.mask(canvas(w, h, [(ring(20, 20, 6, 15), 255)]), w, h)
        self.assertEqual(A.pieces(donut), 1)
        self.assertEqual(A.pieces(A.holes(donut, w)), 1)
        self.assertGreater(A.count(A.holes(donut, w)), 100)
        two = A.mask(canvas(w, h, [(circle(8, 8, 5), 255), (circle(30, 30, 5), 255)]), w, h)
        self.assertEqual(A.pieces(two), 2)
        diag = [0b01, 0b10]                                            # 角だけが触れている
        self.assertEqual(A.pieces(diag), 2)
        self.assertEqual(A.bbox(two), (4, 4, 31, 31))

    def test_make(self):
        w = h = 320
        px = canvas(w, h, [(circle(110, 150, 70), 255), (ring(240, 150, 55, 75), 255), (circle(150, 270, 30), 60)])
        r = A.make(px, w, h, 350)
        self.assertEqual(A.pieces(r.cut), 1)
        self.assertEqual(r.stats["hole_parts"], 1)                      # 輪の中はふさいだ
        self.assertGreater(r.stats["soft"], 0)
        self.assertTrue(all(l & ~c == 0 for l, c in zip(r.line, r.cut)))
        cx, cy, hr = r.hole
        self.assertEqual(r.cut[cy] >> cx & 1, 0)                      # 金具の穴は抜いてある
        self.assertEqual(r.stats["white"], A.count(A.erode(A.mask(px, w, h), w, 1)))
        self.assertLess(r.stats["white"], A.count(A.naive_white(px, w, h)))
        lines = A.describe(r, "top")
        self.assertTrue(any("ふさぎました" in l for l in lines))
        self.assertIsNone(A.make(px, w, h, 350, hole="none").hole)

    def test_soft(self):
        w = h = 320
        px = canvas(w, h, [(circle(160, 140, 80), 255), (circle(160, 250, 50), 60)])
        ex = A.make(px, w, h, 350, hole="none")
        inc = A.make(px, w, h, 350, hole="none", soft="include")
        self.assertGreater(ex.stats["shadow"], 1000)
        self.assertGreater(ex.stats["cut_off"], 1000)                  # 既定：影はカットの形の外
        self.assertEqual(inc.stats["cut_off"], 0)
        self.assertGreater(A.count(inc.cut), A.count(ex.cut))
        self.assertTrue(A.describe(ex, "none")[0].startswith("注意：絵のふちに、うすい影やぼかし"))
        self.assertIn("切り落とされます", A.describe(ex, "none")[1])
        self.assertIn("カットの形に入れました", A.describe(inc, "none")[1])
        aa = canvas(w, h, [(circle(160, 160, 80), 255), (circle(160, 160, 81), 100)])   # ふちのなめらかさだけ
        r = A.make(aa, w, h, 350, hole="none")
        self.assertEqual(r.stats["shadow"], 0)
        self.assertEqual(A.soft_edges(aa, w, h), 0)
        self.assertIsNone(A.soft_note(0))
        self.assertEqual(A.soft_edges(px, w, h), ex.stats["shadow"])
        self.assertIn("うすい影やぼかし", A.soft_note(5))
        self.assertFalse(A.describe(r, "none")[0].startswith("注意"))
        with self.assertRaises(A.AcrylicError):
            A.make(px, w, h, 350, soft="all")

    def test_round(self):
        w, h = 360, 160
        near = canvas(w, h, [(circle(125, 80, 20), 255), (circle(235, 80, 20), 255)])   # 広げたあとのすき間 14px（1mm）
        r = A.make(near, w, h, 350, hole="none")
        self.assertEqual(A.pieces(r.cut), 1)
        far = canvas(w, h, [(circle(110, 80, 20), 255), (circle(250, 80, 20), 255)])     # すき間 44px（3.2mm）
        with self.assertRaisesRegex(A.AcrylicError, "2 つに分かれます"):
            A.make(far, w, h, 350, hole="none")
        L = [0] * 80                                                   # L の字：くぼみの角が丸まる
        for y in range(10, 70):
            L[y] = (((1 << 20) - 1) << 10) | ((((1 << 40) - 1) << 10) if y >= 50 else 0)
        c = A.close(L, 80, 5)
        self.assertEqual(L[49] >> 31 & 1, 0)
        self.assertEqual(c[49] >> 31 & 1, 1)                          # 角のすぐそばは埋まる
        self.assertEqual(c[30] >> 45 & 1, 0)                          # 離れた所は埋まらない

    def test_refuse(self):
        w = h = 120
        two = canvas(w, h, [(circle(20, 20, 10), 255), (circle(100, 100, 10), 255)])
        with self.assertRaisesRegex(A.AcrylicError, "2 つに分かれます"):
            A.make(two, w, h, 350)
        with self.assertRaisesRegex(A.AcrylicError, "不透明な所がありません"):
            A.make(bytes(w * h * 4), w, h, 350)
        one = canvas(w, h, [(circle(60, 60, 20), 255)])
        for kw in (dict(dpi=50), dict(offset_mm=0.5), dict(choke_mm=1.0), dict(hole="side"), dict(dpi=True),
                   dict(soft="none")):
            with self.assertRaises(A.AcrylicError):
                A.make(one, w, h, **{"dpi": 350, **kw})
        with self.assertRaises(ImageTooLargeError):
            A.make(b"\0\0\0\xff" * 29990, 29990, 1, 350)


if __name__ == "__main__":
    unittest.main()
