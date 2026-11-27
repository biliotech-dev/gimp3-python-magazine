# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ4-6〜4-10 穴埋めと、文章で塗らないことのテスト（GIMP なし）。AI のモデルは使わない
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import holefill as H  # noqa: E402
from gpm_core import genedit as G  # noqa: E402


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


def box_mask(w, h, x, y, bw, bh):
    m = bytearray(w * h)
    for yy in range(y, y + bh):
        for xx in range(x, x + bw):
            m[yy * w + xx] = 255
    return bytes(m)


class TestHolefill(unittest.TestCase):
    def test_nearest_not_mean(self):
        w, h = 40, 30
        img = solid(w, h, (200, 200, 200))
        img = blit(img, w, h, 12, 8, 16, 12, (200, 30, 30))
        mask = box_mask(w, h, 12, 8, 16, 12)
        bad = H.naive_mean_fill(img, mask, w, h)
        good = H.nearest_fill(img, mask, w, h)
        # 平均は赤い物の色に近く、周りからのコピーは灰色
        br, bg, bb = bad[(14 * w + 20) * 4:(14 * w + 20) * 4 + 3]
        gr, gg, gb = good[(14 * w + 20) * 4:(14 * w + 20) * 4 + 3]
        self.assertGreater(br, 150)
        self.assertLess(abs(gr - 200) + abs(gg - 200) + abs(gb - 200), 5)
        # 穴の外は、返した画像では透明
        self.assertEqual(good[4 + 3], 0)

    def test_stripes(self):
        w, h = 40, 30
        img = bytearray(w * h * 4)
        for y in range(h):
            rgb = (30, 30, 180) if (y // 6) % 2 == 0 else (30, 160, 40)
            for x in range(w):
                i = (y * w + x) * 4
                img[i:i + 4] = bytes((*rgb, 255))
        img = bytes(img)
        mask = box_mask(w, h, 10, 6, 16, 12)
        good = H.nearest_fill(img, mask, w, h)
        # 穴の上のほうは青い帯、下のほうは緑の帯に近い
        y_blue, y_green = 8, 15
        self.assertLess(abs(good[(y_blue * w + 18) * 4 + 2] - 180), 5)
        self.assertLess(abs(good[(y_green * w + 18) * 4 + 1] - 160), 5)

    def test_move(self):
        w, h = 40, 30
        img = blit(solid(w, h, (200, 200, 200)), w, h, 8, 8, 10, 10, (20, 20, 200))
        mask = box_mask(w, h, 8, 8, 10, 10)
        moved = H.moved_pixels(img, mask, w, h, 12, 0)
        # 元の位置は透明、ずらした先は青い物
        self.assertEqual(moved[(12 * w + 10) * 4 + 3], 0)
        self.assertEqual(moved[(12 * w + 22) * 4: (12 * w + 22) * 4 + 3], bytes((20, 20, 200)))
        with self.assertRaises(H.HoleError):
            H.moved_pixels(img, mask, w, h, 0, 0)
        with self.assertRaises(H.HoleError):
            H.moved_pixels(img, mask, w, h, 1000, 0)

    def test_spot_and_refusals(self):
        w, h = 40, 30
        mask = box_mask(w, h, 2, 2, 30, 20)
        with self.assertRaises(H.HoleError):
            H.check_spot(mask, 100)
        self.assertGreater(H.check_spot(box_mask(w, h, 5, 5, 4, 4), 100), 0)
        with self.assertRaises(H.HoleError):
            H.nearest_fill(solid(w, h, (1, 1, 1)), bytes([255]) * (w * h), w, h)
        with self.assertRaises(Exception):
            H.refuse_real_model("https://example.com/lama.onnx")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                H.refuse_real_model(None)
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)


class TestGrow(unittest.TestCase):
    def test_grow(self):
        w, h = 20, 20
        m = box_mask(w, h, 8, 8, 4, 4)
        g = H.grow_mask(m, w, h, 2)
        self.assertEqual(g[6 * w + 6], 255)
        self.assertEqual(g[5 * w + 5], 0)
        with self.assertRaises(H.HoleError):
            H.grow_mask(m, w, h, 21)


class TestGenedit(unittest.TestCase):
    def test_always_refuses(self):
        sent = []
        G.naive_would_send("https://example.com/generate", sent)
        self.assertEqual(sent[0], "https://example.com/generate")
        with self.assertRaises(G.GenError):
            G.refuse_generate(prompt="空に雲を足して")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                G.refuse_generate(prompt="x")
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
        lines = G.describe_refusal(80, 60, 100, "テスト")
        self.assertTrue(any("100" in l for l in lines))
        self.assertIn(G.NOTE, lines)
        with self.assertRaises(G.GenError):
            G.describe_refusal(10, 10, 1, "あ" * (G.MAX_PROMPT + 1))


if __name__ == "__main__":
    unittest.main()
