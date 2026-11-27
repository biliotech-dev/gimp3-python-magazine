# SPDX-License-Identifier: MIT
"""ステップ4-26〜4-30 の共通部品（GIMP なし）。"""
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))

from gpm_core import chartpix as C
from gpm_core import dimnote as D
from gpm_core import edgetrace as E
from gpm_core import pathblend as B
from gpm_core import edgelines as L


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb, a=255):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


class TestChartPix(unittest.TestCase):
    def test_bar_not_lib(self):
        rows = C.parse_csv("名前,値\nA,10\nB,20\nC,5\n")
        self.assertEqual(len(rows), 3)
        img = C.draw("bar", rows, 80, 60)
        self.assertEqual(len(img), 80 * 60 * 4)
        # 高い棒 B のあたりは青系、低いところより不透明な色が多い
        def col(x, y):
            i = (y * 80 + x) * 4
            return tuple(img[i:i + 3])
        # 軸は下と左にある
        self.assertEqual(col(16, 60 - 1 - 16), (80, 80, 80))
        queued = []
        C.naive_lib(queued)
        self.assertEqual(queued, ["matplotlib"])
        with self.assertRaises(C.ChartPixError) as ctx:
            C.refuse_lib()
        self.assertIn("matplotlib", str(ctx.exception))
        with self.assertRaises(C.ChartPixError):
            C.parse_csv("名前,値\n" + "\n".join(f"x{i},1" for i in range(20)))

    def test_read_size_limit(self):
        with tempfile.TemporaryDirectory() as d:
            big = Path(d) / "big.csv"
            big.write_bytes(b"a" * (C.MAX_BYTES + 1))
            with self.assertRaises(C.ChartPixError) as ctx:
                C.read_csv_text(big)
            self.assertIn("8KB", str(ctx.exception))
            ok = Path(d) / "ok.csv"
            ok.write_text("名前,値\nA,10\nB,20\nC,5\n", encoding="utf-8")
            rows = C.parse_csv(C.read_csv_text(ok))
            self.assertEqual(len(rows), 3)
            link = Path(d) / "link.csv"
            link.symlink_to(ok)
            with self.assertRaises(C.ChartPixError) as ctx:
                C.read_csv_text(link)
            self.assertIn("リンク", str(ctx.exception))


class TestDimNote(unittest.TestCase):
    def test_size_and_hex_not_spec(self):
        data, cw, ch, hx = D.paint(40, 20, (200, 40, 40))
        self.assertEqual((cw, ch), (40 + D.MARGIN * 2, 20 + D.MARGIN * 2))
        self.assertEqual(hx, "#C82828")
        self.assertIn("40", D.describe(40, 20, (200, 40, 40)))
        self.assertIn("#C82828", D.describe(40, 20, (200, 40, 40)))
        # 下の寸法線（y = MARGIN+19+10）が黒い
        y = D.MARGIN + 19 + 10
        x = D.MARGIN + 20
        i = (y * cw + x) * 4
        self.assertEqual(tuple(data[i:i + 4]), (40, 40, 40, 255))
        touched = []
        D.naive_write_source("layer", touched)
        self.assertEqual(touched, ["layer"])
        with self.assertRaises(D.DimNoteError) as ctx:
            D.refuse_spec()
        self.assertIn("仕様書", str(ctx.exception))


class TestEdgeTrace(unittest.TestCase):
    def test_trace_not_box(self):
        w, h = 20, 16
        data = blit(solid(w, h, (0, 0, 0), 0), w, h, 4, 3, 10, 8, (200, 40, 40))
        poly = E.trace(data, w, h)
        self.assertGreaterEqual(len(poly), 4)
        box = E.naive_box(w, h)
        self.assertEqual(box[0], (0.0, 0.0))
        self.assertNotEqual(poly[0], box[0])  # 中の四角から始まる
        with self.assertRaises(E.EdgeTraceError) as ctx:
            E.refuse_lib()
        self.assertIn("potrace", str(ctx.exception))
        with self.assertRaises(E.EdgeTraceError):
            E.trace(solid(w, h, (0, 0, 0), 0), w, h)

    def test_trace_refuses_too_many(self):
        # 半径 180 の円は、間引きのあとも 400 点を超える
        from gpm_core import pathbool as P
        w = h = 400
        cx = cy = 200
        r2 = 180 * 180
        data = bytearray(w * h * 4)
        mask = bytearray(w * h)
        for y in range(h):
            for x in range(w):
                if (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r2:
                    i = (y * w + x) * 4
                    data[i:i + 4] = bytes((200, 40, 40, 255))
                    mask[y * w + x] = 1
        with self.assertRaises(E.EdgeTraceError) as ctx:
            E.trace(bytes(data), w, h)
        self.assertIn("400", str(ctx.exception))
        with self.assertRaises(P.PathBoolError) as ctx:
            P._trace(mask, w, h)
        self.assertIn("400", str(ctx.exception))
        self.assertIn("多すぎ", str(ctx.exception))



class TestPathBlend(unittest.TestCase):
    def test_mid_not_overlay(self):
        a = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        b = [(10.0, 0.0), (20.0, 0.0), (20.0, 10.0), (10.0, 10.0)]
        mids = B.intermediates(a, b, 1)
        self.assertEqual(len(mids), 1)
        self.assertEqual(mids[0][0], (5.0, 0.0))
        over = B.naive_overlay(a, b)
        self.assertEqual(over[0][0], (0.0, 0.0))
        with self.assertRaises(B.PathBlendError):
            B.check_pair(a, a[:3])


class TestEdgeLines(unittest.TestCase):
    def test_edge_not_threshold(self):
        w, h = 20, 16
        data = blit(solid(w, h, (245, 245, 245)), w, h, 5, 4, 8, 8, (20, 20, 20))
        out = L.lines(data, w, h, 40)
        # 四角のふち付近に線があり、遠い地は透明
        def a(x, y):
            return out[(y * w + x) * 4 + 3]
        self.assertEqual(a(0, 0), 0)
        # 左のふち x=5 のどこかに線
        self.assertTrue(any(a(5, y) == 255 for y in range(4, 12)))
        naive = L.naive_threshold(data, w, h, 128)
        # 失敗の見本は全面不透明
        self.assertTrue(all(naive[i + 3] == 255 for i in range(0, len(naive), 4)))
        with self.assertRaises(L.EdgeLinesError) as ctx:
            L.refuse_cv()
        self.assertIn("OpenCV", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
