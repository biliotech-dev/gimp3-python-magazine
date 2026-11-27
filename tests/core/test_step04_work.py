# SPDX-License-Identifier: MIT
"""ステップ4-36〜4-40 の共通部品（GIMP なし）。"""
import io
import zipfile
import unittest
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))

from gpm_core import booknum as B
from gpm_core import docwhite as W
from gpm_core import dustmark as D
from gpm_core import furnplace as F
from gpm_core import pngio
from gpm_core import slideset as S


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def put(data, w, h, x, y, rgb, a=255):
    px = bytearray(data)
    i = (y * w + x) * 4
    r, g, b = rgb
    px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


def blit(base, w, h, x, y, bw, bh, rgb, a=255):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


def px(data, w, x, y):
    i = (y * w + x) * 4
    return list(data[i:i + 4])


class TestFurnPlace(unittest.TestCase):
    def test_place_on_floor_not_corner(self):
        furn = solid(8, 10, (0, 0, 0), 0)
        furn = blit(furn, 8, 10, 1, 1, 6, 8, (200, 40, 40))
        out, ox, oy, fy = F.place(furn, 8, 10, 40, 30, x=10, floor_y=25, max_side=80, shadow=True)
        self.assertEqual(fy, 25)
        # 不透明な下端（y=8）が床 25 に来る
        self.assertEqual(px(out, 40, 10 + 1, 25)[:3], [200, 40, 40])
        # 床より下（26 以降）に家具の赤はない。影は黒
        self.assertNotEqual(px(out, 40, 13, 26)[:3], [200, 40, 40])
        # 左上には置かない
        naive = F.naive_corner(furn, 8, 10, 40, 30)
        self.assertEqual(px(naive, 40, 1, 1)[:3], [200, 40, 40])
        self.assertEqual(px(out, 40, 1, 1)[3], 0)
        with self.assertRaises(F.FurnPlaceError) as ctx:
            F.refuse_stage()
        self.assertIn("部屋に自動で置くモデルではありません", str(ctx.exception))
        empty = solid(8, 8, (0, 0, 0), 0)
        with self.assertRaises(F.FurnPlaceError) as ctx:
            F.place(empty, 8, 8, 40, 30, x=2, floor_y=20)
        self.assertIn("不透明な家具", str(ctx.exception))
        self.assertIn("自動では置いていない", F.describe(10, 25, True))


class TestDocWhite(unittest.TestCase):
    def test_flatten_not_threshold(self):
        # 左半分だけ暗い紙の上に、両側へ黒い点（文字の代わり）
        data = solid(32, 16, (240, 240, 240))
        data = blit(data, 32, 16, 0, 0, 16, 16, (100, 100, 100))
        data = blit(data, 32, 16, 4, 6, 3, 4, (20, 20, 20))
        data = blit(data, 32, 16, 20, 6, 3, 4, (20, 20, 20))
        out, paper = W.flatten(data, 32, 16)
        self.assertGreater(paper, 50)
        # 暗い側の紙も白に近づく
        paper_l = px(out, 32, 1, 1)
        paper_r = px(out, 32, 30, 1)
        self.assertGreaterEqual(paper_l[0], 220)
        self.assertGreaterEqual(paper_r[0], 220)
        # 文字は暗い
        ink_l = px(out, 32, 5, 7)
        ink_r = px(out, 32, 21, 7)
        self.assertLess(ink_l[0], 80)
        self.assertLess(ink_r[0], 80)
        naive = W.naive_threshold(data, 32, 16, 128)
        # 失敗見本では暗い側の紙も黒になりやすい
        self.assertEqual(px(naive, 32, 1, 1)[0], 0)
        with self.assertRaises(W.DocWhiteError) as ctx:
            W.refuse_scan()
        self.assertIn("スキャンアプリではありません", str(ctx.exception))
        self.assertIn("文字は読んでいない", W.describe(paper))


class TestSlideSet(unittest.TestCase):
    def test_pptx_not_bare_zip(self):
        a = solid(12, 8, (200, 40, 40))
        b = solid(10, 10, (40, 80, 180))
        raw = S.build_pptx([(a, 12, 8), (b, 10, 10)])
        self.assertGreater(len(raw), 100)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = set(z.namelist())
            self.assertIn("[Content_Types].xml", names)
            self.assertIn("ppt/presentation.xml", names)
            self.assertIn("ppt/slides/slide1.xml", names)
            self.assertIn("ppt/slides/slide2.xml", names)
            self.assertIn("ppt/media/image1.png", names)
            self.assertIn("ppt/media/image2.png", names)
            # 中の PNG は読める
            png = z.read("ppt/media/image1.png")
            w, h, ch, rows = pngio.read(png)
            self.assertEqual((w, h, ch), (12, 8, 4))
            # XML は整形式
            ET.fromstring(z.read("ppt/presentation.xml"))
            ET.fromstring(z.read("ppt/slides/slide1.xml"))
        naive = S.naive_zip([pngio.write(12, 8, 4, [a[y * 12 * 4:(y + 1) * 12 * 4] for y in range(8)])])
        with zipfile.ZipFile(io.BytesIO(naive)) as z:
            self.assertNotIn("ppt/presentation.xml", z.namelist())
        with self.assertRaises(S.SlideSetError) as ctx:
            S.refuse_deck()
        self.assertIn("完成資料にはなりません", str(ctx.exception))
        with self.assertRaises(S.SlideSetError) as ctx:
            S.refuse_lib()
        self.assertIn("python-pptx", str(ctx.exception))
        with self.assertRaises(S.SlideSetError):
            S.build_pptx([])
        self.assertIn("完成資料にはならない", S.describe(2))


class TestBookNum(unittest.TestCase):
    def test_numbers_and_spreads_not_same(self):
        pages = []
        colors = [(220, 80, 80), (80, 180, 80), (80, 80, 200), (200, 200, 80)]
        for c in colors:
            pages.append((solid(24, 28, c), 24, 28))
        stamped = B.stamp(pages, start=1)
        self.assertEqual([t[3] for t in stamped], [1, 2, 3, 4])
        # 1 と 3（奇数）は右下、2 と 4（偶数）は左下。背景色と違う画素がある
        def ink_left(data, w, h):
            # 左下 10×8
            for y in range(h - 8, h):
                for x in range(0, 10):
                    p = px(data, w, x, y)
                    if p[:3] == [20, 20, 20]:
                        return True
            return False

        def ink_right(data, w, h):
            for y in range(h - 8, h):
                for x in range(w - 10, w):
                    p = px(data, w, x, y)
                    if p[:3] == [20, 20, 20]:
                        return True
            return False

        self.assertTrue(ink_right(stamped[0][0], 24, 28))
        self.assertFalse(ink_left(stamped[0][0], 24, 28))
        self.assertTrue(ink_left(stamped[1][0], 24, 28))
        self.assertFalse(ink_right(stamped[1][0], 24, 28))
        sheet, sw, sh, ns = B.spreads(stamped)
        self.assertEqual(ns, 2)
        self.assertEqual((sw, sh), (24 * 2 + 2, 28 * 2 + 2))
        # 左上は 1 ページ目の色
        self.assertEqual(px(sheet, sw, 2, 2)[:3], [220, 80, 80])
        # 右上は 2 ページ目
        self.assertEqual(px(sheet, sw, 24 + 2 + 2, 2)[:3], [80, 180, 80])
        naive = B.naive_same_number(pages, 1)
        # 失敗見本はどれも左下に打つ（left=True）
        self.assertTrue(ink_left(naive[0], 24, 28))
        with self.assertRaises(B.BookNumError) as ctx:
            B.refuse_printshop()
        self.assertIn("印刷所の面付けそのものにはなりません", str(ctx.exception))
        with self.assertRaises(B.BookNumError):
            B.stamp(pages[:1], 1)
        self.assertIn("面付けそのものにはならない", B.describe(4, 1, 2))


class TestDustMark(unittest.TestCase):
    def test_same_spot_not_one_frame(self):
        # 3 枚。同じ位置 (4,3) に暗い 2×2。1 枚目だけ別の位置に暗い点。3 枚目は違う場所に大きい暗い塊
        frames = []
        for i, bg in enumerate(((200, 200, 200), (180, 210, 190), (190, 180, 210))):
            im = solid(24, 16, bg)
            im = blit(im, 24, 16, 4, 3, 2, 2, (20, 20, 20))
            if i == 0:
                im = blit(im, 24, 16, 18, 10, 2, 2, (20, 20, 20))
            if i == 2:
                im = blit(im, 24, 16, 14, 8, 8, 6, (30, 30, 30))
            frames.append((im, 24, 16))
        out, w, h, count = D.marks(frames, delta=30, radius=4)
        self.assertEqual((w, h), (24, 16))
        self.assertEqual(count, 1)
        # 印は塵の近く（十字）
        marked = any(px(out, 24, x, y)[:3] == [200, 30, 30]
                     for y in range(1, 7) for x in range(2, 8))
        self.assertTrue(marked)
        # 1 枚目だけの点の付近には印がない
        other = any(px(out, 24, x, y)[:3] == [200, 30, 30]
                    for y in range(8, 14) for x in range(16, 22))
        self.assertFalse(other)
        naive = D.naive_one(frames[0][0], 24, 16, 80)
        # 失敗見本は 1 枚目の両方を印にする
        self.assertEqual(px(naive, 24, 4, 3)[:3], [200, 30, 30])
        self.assertEqual(px(naive, 24, 18, 10)[:3], [200, 30, 30])
        with self.assertRaises(D.DustMarkError) as ctx:
            D.refuse_clean()
        self.assertIn("ゴミ取りにはなりません", str(ctx.exception))
        with self.assertRaises(D.DustMarkError):
            D.marks(frames[:1])
        self.assertIn("ゴミ取りにはならない", D.describe(1, 3))


if __name__ == "__main__":
    unittest.main()
