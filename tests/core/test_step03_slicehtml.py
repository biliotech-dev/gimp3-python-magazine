# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import slicehtml as S  # noqa: E402


class TestSliceHtml(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(S.edges([150, 250], 400), [0, 150, 250, 400])
        self.assertEqual(S.edges([0, 200, 200, 400, 500, -3], 400), [0, 200, 400])   # 端・重なり・外は除く
        self.assertEqual(S.edges([], 300), [0, 300])
        self.assertEqual(S.dropped([0, 200, 200, 400], 400), (1, 2))
        with self.assertRaises(S.SliceError):
            S.edges(list(range(1, S.MAX_GUIDES + 2)), 10000)

    def test_pieces(self):
        ps = S.pieces([0, 150, 400], [0, 100, 300])
        self.assertEqual([(p.row, p.col, p.x, p.y, p.w, p.h) for p in ps],
                         [(1, 1, 0, 0, 150, 100), (1, 2, 150, 0, 250, 100), (2, 1, 0, 100, 150, 200), (2, 2, 150, 100, 250, 200)])
        self.assertTrue(all(p.w > 0 and p.h > 0 for p in ps))
        with self.assertRaises(S.SliceError):
            S.pieces(list(range(0, 22)), list(range(0, 22)))        # 21×21＝441 枚

    def test_names_sort(self):
        ps = S.pieces(list(range(0, 12)), [0, 1])
        names = [S.piece_name("b", p, 1, 11, ".png") for p in ps]
        self.assertEqual(names[:2], ["b_r01_c01.png", "b_r01_c02.png"])
        self.assertEqual(sorted(names), names)                       # 桁がそろっているので、名前の順が並びの順

    def test_src_quoted(self):
        src = S.src_of("sale#1 夏_r01_c01.png")
        self.assertEqual(urlsplit(src).path, src)                    # 「#」で切れない
        self.assertNotIn("#", src)
        self.assertNotIn(" ", src)
        self.assertEqual(S.src_of('a"b<c.png'), "images/a%22b%3Cc.png")

    def test_page_escapes(self):
        xs, ys = [0, 150, 400], [0, 100, 300]
        ps = S.pieces(xs, ys)
        names = [S.piece_name("x", p, 2, 2, ".png") for p in ps]
        h = S.page('<script>alert(1)</script>"', xs, ys, names, ps)
        self.assertNotIn("<script", h)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;&quot;", h)
        self.assertIn("grid-template-columns: 150px 250px; grid-template-rows: 100px 200px; width: 400px;", h)
        self.assertEqual(h.count("<img "), 4)
        self.assertIn('<img src="images/x_r02_c02.png" width="250" height="200" alt="">', h)


if __name__ == "__main__":
    unittest.main()
