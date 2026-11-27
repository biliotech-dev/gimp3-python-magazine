# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-61 配色パレットの部品のテスト（GIMP なしで動く）。AI は使わない
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import palette as P  # noqa: E402
from gpm_core.pixel import parse_gpl  # noqa: E402


def scene(seed=1):
    """青い空 50%・オレンジの夕日 30%・濃い緑の丘 20%。どれもざらつき（±10）つき。"""
    rnd = random.Random(seed)
    out = bytearray()
    for i in range(10000):
        base = (70, 130, 200) if i < 5000 else (240, 140, 40) if i < 8000 else (30, 70, 40)
        out += bytes(min(255, max(0, v + rnd.randint(-10, 10))) for v in base) + b"\xff"
    return bytes(out)


class TestPalette(unittest.TestCase):
    def test_median_cut_finds_three_regions(self):
        px, skipped = P.pixels(scene())
        self.assertEqual((len(px), skipped), (10000, 0))
        cols = P.median_cut(px, 3)
        self.assertEqual([round(s, 2) for _, s in cols], [0.5, 0.3, 0.2])
        for got, want in zip([c for c, _ in cols], [(70, 130, 200), (240, 140, 40), (30, 70, 40)]):
            self.assertLess(P.dist(got, want), 8)
        self.assertGreater(P.min_gap([c for c, _ in cols]), 100)
        self.assertEqual(P.median_cut(px, 3), P.median_cut(px, 3))          # 毎回同じ
        old = P.median_cut(px, 3, split="median")                          # 昔ながらの半分割りは、同じ色の中で割ってしまう
        self.assertNotEqual([round(s, 2) for _, s in old], [0.5, 0.3, 0.2])
        self.assertEqual(sorted(round(s, 2) for _, s in old), [0.26, 0.26, 0.48])
        wide = P.median_cut(px, 12)                                        # 3 つの色しかない写真に 12 色を頼んでも、近い色はまとめる
        self.assertEqual(len(wide), 3)
        self.assertEqual(len(P.median_cut(px, 12, merge=False)), 12)
        self.assertGreaterEqual(P.min_gap([c for c, _ in wide]), P.MERGE_GAP)
        self.assertEqual(len(P.median_cut([(5, 5, 5)] * 50, 6)), 1)        # 1 色しかなければ 1 色

    def test_naive_failures(self):
        px, _ = P.pixels(scene())
        mean = P.naive_mean(px)
        self.assertLess(P.near_share(px, mean), 0.02)                      # 平均の色の画素は、ほとんどない
        top = P.naive_top(px, 5)
        self.assertLess(P.min_gap(top), 12)                                # 正確に同じ色を数えると、似た色ばかり
        self.assertGreater(P.min_gap([c for c, _ in P.median_cut(px, 5)]), P.MERGE_GAP)

    def test_transparent_not_counted(self):
        data = bytearray(scene())
        for i in range(0, 4 * 2500, 4):                                    # 空の半分を透明にする（下の色は黒）
            data[i:i + 4] = b"\x00\x00\x00\x00"
        px, skipped = P.pixels(bytes(data))
        self.assertEqual((len(px), skipped), (7500, 2500))
        self.assertNotIn((0, 0, 0), [c for c, _ in P.median_cut(px, 4)])
        allpx = [(data[i], data[i + 1], data[i + 2]) for i in range(0, len(data), 4)]
        black = max(P.median_cut(allpx, 4), key=lambda t: -sum(t[0]))
        self.assertLess(sum(black[0]), 30)                                 # 数えると、黒が代表の色に入る

    def test_order_and_text(self):
        cols = [((200, 30, 30), 0.4), ((30, 30, 200), 0.3), ((128, 128, 128), 0.2), ((30, 200, 30), 0.1)]
        self.assertEqual([c for c, _ in P.order(cols, "hue")], [(200, 30, 30), (30, 200, 30), (30, 30, 200), (128, 128, 128)])
        lt = [((10, 10, 10), 0.5), ((250, 250, 250), 0.3), ((128, 128, 128), 0.2)]
        self.assertEqual([c for c, _ in P.order(lt, "light")], [(250, 250, 250), (128, 128, 128), (10, 10, 10)])
        self.assertEqual(P.order(cols, "share"), cols)
        self.assertEqual((P.text_color((250, 250, 250)), P.text_color((20, 20, 20))), ("#000000", "#FFFFFF"))
        with self.assertRaises(P.PaletteError):
            P.order(cols, "random")

    def test_gpl_and_limits(self):
        cols = [(1, 2, 3), (255, 0, 10), (70, 130, 200)]
        txt = P.gpl_text("夕日の海", cols)
        self.assertEqual(parse_gpl(txt), cols)                             # 本体の読み方で読み直せる
        self.assertTrue(txt.startswith("GIMP Palette\nName: 夕日の海\n"))
        for bad in ("", " ", "a\nName: x", "a\u202eb", "a\x00b", "あ" * 41, None, 5):
            with self.assertRaises(P.PaletteError):
                P.check_name(bad)
        for bad in (1, 13, True, 2.5, "6"):
            with self.assertRaises(P.PaletteError):
                P.check_count(bad)
        with self.assertRaises(P.PaletteError):
            P.pixels(b"\x00" * 7)
        with self.assertRaises(P.PaletteError):
            P.pixels(b"\x00" * (4 * (P.MAX_PIXELS + 1)))
        self.assertEqual(P.file_names(6), ("palette-6.png", "palette-6.gpl"))
        self.assertEqual(P.hex_of((1, 171, 255)), "#01ABFF")
        self.assertEqual(P.describe([((1, 2, 3), 0.5)], 7), ["1. #010203（50%）", "透明に近い画素 7 個は数えていません"])


if __name__ == "__main__":
    unittest.main()
