# SPDX-License-Identifier: MIT
"""ステップ4-16〜4-20 の手元計算（深さ・特徴点・OCR のモデルと外の演算ライブラリは使わない）。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import focusstack as FS  # noqa: E402
from gpm_core import alignshift as AL  # noqa: E402
from gpm_core import aslread as AR  # noqa: E402
from gpm_core import imgtext as IT  # noqa: E402
from gpm_core import pathbool as PB  # noqa: E402


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, 255))
    return bytes(px)


def px(data, w, x, y):
    i = (y * w + x) * 4
    return list(data[i:i + 4])


class TestFocusStack(unittest.TestCase):
    def test_sharpest_not_average(self):
        w, h = 40, 30
        soft = solid(w, h, (200, 200, 200))
        a = blit(soft, w, h, 8, 6, 3, 18, (20, 20, 20))
        b = blit(soft, w, h, 28, 6, 3, 18, (20, 20, 20))
        avg = FS.naive_average([a, b], w, h)
        stacked = FS.stack_sharpest([a, b], w, h)
        # 平均だと左の線が灰色に寄る。重ねると左も右も暗い
        self.assertGreater(px(avg, w, 9, 15)[0], 80)
        self.assertLess(px(stacked, w, 9, 15)[0], 40)
        self.assertLess(px(stacked, w, 29, 15)[0], 40)
        with self.assertRaises(FS.FocusStackError):
            FS.check_layers([(w, h)])
        with self.assertRaises(Exception):
            FS.refuse_real_model("https://example.com/depth.onnx")


class TestAlignShift(unittest.TestCase):
    def test_find_and_place(self):
        w, h = 40, 30
        a = blit(solid(w, h, (220, 220, 220)), w, h, 8, 8, 10, 10, (20, 20, 20))
        b = blit(solid(w, h, (220, 220, 220)), w, h, 12, 10, 10, 10, (20, 20, 20))
        dx, dy, _e1, _e0, edge = AL.find_offset(a, b, w, h)
        # B の四角は右へ 4、下へ 2。B を左上へ戻す
        self.assertEqual((dx, dy, edge), (-4, -2, False))
        joined, cw, ch = AL.place_shifted(a, b, w, h, dx, dy)
        self.assertGreaterEqual(cw, w)
        # 合わせたあと、A の四角の位置は暗い
        # place: ox=min(0,-4)=-4, A at (4,2) on canvas, B at (0,0)
        # A square originally (8,8) goes to (12,10) on canvas; B square (12,10) goes to (8,8)
        # Wait: B shifted by (-4,-2): B square at (12,10) -> (8,8), which matches A.
        self.assertEqual(px(joined, cw, 8 - min(0, dx), 8 - min(0, dy))[:3], [20, 20, 20])
        with self.assertRaises(AL.AlignShiftError):
            AL.refuse_features()
        with self.assertRaises(AL.AlignShiftError):
            AL.check_result(0, 0, False)
        with self.assertRaises(Exception):
            AL.refuse_real_model("https://example.com/sift.onnx")


class TestAslRead(unittest.TestCase):
    def test_sample_and_refusals(self):
        data = AR.sample_bytes()
        doc = AR.parse_bytes(data)
        self.assertEqual(doc["version"], 2)
        self.assertEqual(len(doc["styles"]), 1)
        self.assertEqual(doc["styles"][0]["name"], "青い重ね")
        self.assertEqual(doc["styles"][0]["effects"][0]["label"], "カラーオーバーレイ")
        executed = []
        AR.naive_eval(data, executed)
        self.assertEqual(executed, ["eval"])
        with self.assertRaises(AR.AslError):
            AR.parse_bytes(b"\x00\x01XXXX")
        with self.assertRaises(AR.AslError):
            AR.parse_bytes(b"\x00\x02" + b"XXXX" + b"\x00" * 20)
        lines = AR.describe(doc)
        self.assertTrue(any("青い重ね" in l for l in lines))
        self.assertIn(AR.NOTE, lines)


class TestImgText(unittest.TestCase):
    def test_boxes_not_ocr(self):
        w, h = 40, 30
        data = solid(w, h, (240, 240, 240))
        data = blit(data, w, h, 4, 8, 6, 8, (20, 20, 20))
        data = blit(data, w, h, 16, 8, 6, 8, (20, 20, 20))
        boxes = IT.find_boxes(data, w, h)
        self.assertEqual(len(boxes), 2)
        self.assertEqual(boxes[0][:2], (4, 8))
        one = IT.naive_one_box(data, w, h)
        self.assertEqual(len(one), 1)
        self.assertGreater(one[0][2], 10)  # 2 つを 1 つの四角にまとめる
        queued = []
        IT.naive_would_send("https://example.com/ocr", queued)
        self.assertEqual(queued, ["https://example.com/ocr"])
        with self.assertRaises(IT.ImgTextError):
            IT.refuse_ocr()
        with self.assertRaises(Exception):
            IT.refuse_real_model("https://example.com/tesseract.traineddata")


class TestPathBool(unittest.TestCase):
    def test_union_subtract(self):
        a = [(5, 5), (25, 5), (25, 20), (5, 20)]
        b = [(15, 10), (35, 10), (35, 25), (15, 25)]
        u, mu = PB.operate(a, b, "union", 40, 30)
        self.assertGreaterEqual(len(u), 4)
        self.assertTrue(mu[12 * 40 + 10])   # A だけ
        self.assertTrue(mu[22 * 40 + 30])   # B だけ
        self.assertTrue(mu[15 * 40 + 20])   # 重なり
        s, ms = PB.operate(a, b, "subtract", 40, 30)
        self.assertTrue(ms[8 * 40 + 8])
        self.assertFalse(ms[15 * 40 + 20])
        with self.assertRaises(PB.PathBoolError):
            PB.refuse_lib()
        na, nb = PB.naive_overlay(a, b)
        self.assertEqual(na[0], (5, 5))


if __name__ == "__main__":
    unittest.main()
