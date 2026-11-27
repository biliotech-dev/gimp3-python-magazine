# SPDX-License-Identifier: MIT
"""ステップ4-31〜4-35 の共通部品（GIMP なし）。"""
import hashlib
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))

from gpm_core import axissnap as A
from gpm_core import dupfind as F
from gpm_core import pngio
from gpm_core import refplace as R
from gpm_core import standup as U
from gpm_core import vjoin as V


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def put(data, w, h, x, y, rgb, a=255):
    px = bytearray(data)
    i = (y * w + x) * 4
    r, g, b = rgb
    px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


def write_png(path: Path, data: bytes, w: int, h: int) -> None:
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    path.write_bytes(pngio.write(w, h, 4, rows))


class TestRefPlace(unittest.TestCase):
    def test_scale_and_not_window(self):
        data = solid(40, 20, (200, 40, 40))
        small, nw, nh = R.scale_down(data, 40, 20, 20)
        self.assertEqual((nw, nh), (20, 10))
        self.assertEqual(small[0:3], bytes((200, 40, 40)))
        ox, oy = R.place_offset(80, 40, nw, nh, "右下")
        self.assertEqual((ox, oy), (60, 30))
        opened = []
        R.naive_window(opened)
        self.assertEqual(opened, ["window"])
        with self.assertRaises(R.RefPlaceError) as ctx:
            R.refuse_window()
        self.assertIn("別ウィンドウ", str(ctx.exception))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ref.png"
            write_png(p, data, 40, 20)
            got, w, h = R.read_local_png(p)
            self.assertEqual((w, h), (40, 20))
            self.assertEqual(got[0:4], bytes((200, 40, 40, 255)))
            link = Path(d) / "link.png"
            link.symlink_to(p)
            with self.assertRaises(R.RefPlaceError) as ctx:
                R.read_local_png(link)
            self.assertIn("リンク", str(ctx.exception))


class TestDupFind(unittest.TestCase):
    def test_same_pixels_not_name(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a = solid(4, 2, (10, 20, 30))
            b = solid(4, 2, (200, 40, 40))
            write_png(d / "one.png", a, 4, 2)
            write_png(d / "two.png", a, 4, 2)
            write_png(d / "other.png", b, 4, 2)
            rows = F.scan(d)
            self.assertEqual(len(rows), 3)
            self.assertEqual(F.dup_groups(rows), 1)
            self.assertIn("同じ画素", F.describe(rows))
            names = {r["name"]: r["group"] for r in rows}
            self.assertEqual(names["one.png"], names["two.png"])
            self.assertEqual(names["other.png"], "—")
            naive = F.naive_by_name(["a/x.png", "b/x.png", "c/y.png"])
            self.assertEqual(naive, [["a/x.png", "b/x.png"]])
            with self.assertRaises(F.DupFindError) as ctx:
                F.refuse_lib()
            self.assertIn("imagehash", str(ctx.exception))


class TestVJoin(unittest.TestCase):
    def test_overlap_not_stack(self):
        w, h = 12, 16
        top = solid(w, h, (200, 40, 40))
        # 下 8 行は緑
        top = bytearray(top)
        for y in range(8, 16):
            for x in range(w):
                i = (y * w + x) * 4
                top[i:i + 4] = bytes((40, 160, 40, 255))
        top = bytes(top)
        # 下の絵の上 8 行は同じ緑、残りは青
        bot = solid(w, h, (40, 80, 200))
        bot = bytearray(bot)
        for y in range(8):
            for x in range(w):
                i = (y * w + x) * 4
                bot[i:i + 4] = bytes((40, 160, 40, 255))
        bot = bytes(bot)
        out, ow, oh, ov = V.join([(top, w, h), (bot, w, h)])
        self.assertEqual((ow, oh), (w, 24))
        self.assertEqual(ov, [8])
        # つなぎ目の直後は青
        i = (16 * w + 0) * 4
        self.assertEqual(tuple(out[i:i + 3]), (40, 80, 200))
        naive, nw, nh = V.naive_stack([(top, w, h), (bot, w, h)])
        self.assertEqual(nh, 32)
        self.assertNotEqual(oh, nh)
        with self.assertRaises(V.VJoinError) as ctx:
            V.refuse_lib()
        self.assertIn("Stitcher", str(ctx.exception))
        with self.assertRaises(V.VJoinError):
            V.join([(top, w, h)])


class TestStandUp(unittest.TestCase):
    def test_warp_not_crop(self):
        w, h = 40, 30
        data = solid(w, h, (245, 245, 245))
        # 台形の中を赤で塗る
        data = bytearray(data)
        for y in range(6, 24):
            t = (y - 6) / 18
            x0 = int(round(8 + t * 4))
            x1 = int(round(28 - t * 4))
            for x in range(x0, x1):
                i = (y * w + x) * 4
                data[i:i + 4] = bytes((200, 40, 40, 255))
        data = bytes(data)
        quad = [(8.0, 6.0), (28.0, 6.0), (24.0, 24.0), (12.0, 24.0)]
        out, ow, oh = U.warp(data, w, h, quad)
        self.assertGreaterEqual(ow, 10)
        self.assertGreaterEqual(oh, 10)
        # 中央は赤い
        cx, cy = ow // 2, oh // 2
        i = (cy * ow + cx) * 4
        self.assertEqual(out[i + 3], 255)
        self.assertGreater(out[i], 150)
        crop, cw, ch = U.naive_crop(data, w, h, quad)
        self.assertNotEqual((ow, oh), (cw, ch))
        with self.assertRaises(U.StandUpError) as ctx:
            U.refuse_detect()
        self.assertIn("垂直", str(ctx.exception))


class TestAxisSnap(unittest.TestCase):
    def test_snap_not_threshold(self):
        w, h = 20, 16
        data = solid(w, h, (245, 245, 245), 0)
        # ほぼ水平（1 画素だけずれた）線
        for x in range(2, 16):
            y = 5 if x < 10 else 6
            data = put(data, w, h, x, y, (20, 20, 20))
        # ななめ
        data = put(data, w, h, 3, 10, (20, 20, 20))
        data = put(data, w, h, 4, 11, (20, 20, 20))
        data = put(data, w, h, 5, 12, (20, 20, 20))
        out, hc, vc = A.snap(data, w, h)
        self.assertEqual(hc, 1)
        self.assertEqual(vc, 0)
        # そろえた水平線は 1 行
        rows = [y for y in range(h) if any(out[(y * w + x) * 4 + 3] == 255 and x < 16 and x >= 2 for x in range(w))]
        self.assertEqual(len([y for y in rows if 4 <= y <= 7]), 1)
        naive = A.naive_threshold(data, w, h)
        # 失敗の見本は、ずれの 2 行が残る
        naive_rows = [y for y in range(h) if any(naive[(y * w + x) * 4 + 3] == 255 for x in range(w))]
        self.assertGreaterEqual(len([y for y in naive_rows if 4 <= y <= 7]), 2)
        with self.assertRaises(A.AxisSnapError) as ctx:
            A.refuse_plan()
        self.assertIn("間取り", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
