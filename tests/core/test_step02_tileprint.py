# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-12 の共通部品（gpm_core.tileprint）のテスト（GIMP なしで動く）。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import tileprint  # noqa: E402
from gpm_core.tileprint import TileError  # noqa: E402


class TestPlan(unittest.TestCase):
    def test_a3_on_a4(self):
        p = tileprint.make_plan(3000, 2121, "a3", "a4")
        self.assertEqual((p.poster, p.landscape, p.rows, p.cols), ((420.0, 297.0), True, 2, 2))
        self.assertEqual(p.spare, (72.0, 46.5))       # (287+277-420)/2・(200+190-297)/2
        t = p.tiles[1]
        self.assertEqual((t.row, t.col, t.area.x, t.area.w), (0, 1, 205.0, 287.0))   # ずらす幅 277 − 余り 72
        self.assertEqual((p.tiles[0].area.x, p.tiles[0].area.y), (-72.0, -46.5))
        self.assertEqual([x.label for x in p.tiles], ["1-1 / 4", "1-2 / 4", "2-1 / 4", "2-2 / 4"])

    def test_tiles_cover_poster(self):
        for poster in tileprint.POSTERS:
            for sheet in tileprint.SHEETS:
                if poster == "a3" and sheet == "a3":
                    continue
                p = tileprint.make_plan(2000, 3000, poster, sheet)
                first, last = p.tiles[0].area, p.tiles[-1].area
                self.assertLessEqual(first.x, 1e-9)
                self.assertLessEqual(first.y, 1e-9)
                self.assertGreaterEqual(last.x + last.w + 1e-9, p.poster[0])
                self.assertGreaterEqual(last.y + last.h + 1e-9, p.poster[1])
                # 余りは四方に同じだけ（左の余り＝右の余り、上の余り＝下の余り）
                self.assertAlmostEqual(-first.x, last.x + last.w - p.poster[0])
                self.assertAlmostEqual(-first.y, last.y + last.h - p.poster[1])
                if p.cols > 1:            # 1 列少なければ足りない（むだな紙を出さない）
                    pw = p.tiles[0].area.w
                    self.assertLess((p.cols - 2) * (pw - p.overlap) + pw, p.poster[0])

    def test_neighbours_overlap(self):
        p = tileprint.make_plan(3000, 2121, "a2", "a4", overlap=15)
        a, b = p.tiles[0].area, p.tiles[1].area
        self.assertAlmostEqual(a.x + a.w - b.x, 15)
        self.assertTrue(p.tiles[0].glue_right and p.tiles[0].glue_bottom)
        self.assertFalse(p.tiles[-1].glue_right or p.tiles[-1].glue_bottom)

    def test_auto_orientation_fewer_pages(self):
        auto = tileprint.make_plan(3000, 2121, "a2", "a4")
        for o in ("portrait", "landscape"):
            self.assertLessEqual(auto.pages, tileprint.make_plan(3000, 2121, "a2", "a4", o).pages)

    def test_image_dpi_and_notes(self):
        p = tileprint.make_plan(3000, 2121, "a2", "a4")
        self.assertAlmostEqual(p.image_dpi, 3000 / (594 / 25.4))
        self.assertTrue(any("ぼやけ" in n for n in tileprint.notes(p)))
        p0 = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=0, margin=1)
        n = tileprint.notes(p0)
        self.assertTrue(any("すき間" in x for x in n) and any("説明書" in x for x in n))

    def test_label_places(self):
        p = tileprint.make_plan(3000, 2121, "a3", "a4")
        self.assertEqual([t.label_at for t in p.tiles], ["bottom", "bottom", "right", "extra_b"])
        p = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=4)
        self.assertEqual(p.tiles[0].label_at, "extra_t")     # のりしろが狭いので、ポスターの外の上の余り（46.5mm）に書く

    def test_refuse(self):
        bad = [dict(src_w=8001), dict(poster="a0"), dict(sheet="b5"), dict(orient="up"),
               dict(overlap=31), dict(overlap=-1), dict(margin=21), dict(overlap=float("nan")),
               dict(overlap=True), dict(poster="a3", sheet="a3")]
        for kw in bad:
            args = dict(src_w=3000, src_h=2121)
            args.update(kw)
            with self.assertRaises(TileError, msg=kw):
                tileprint.make_plan(**args)

    def test_describe(self):
        s = tileprint.describe(tileprint.make_plan(3000, 2121, "a3", "a4"))
        self.assertIn("A4（横）4 枚（2 行 × 2 列）", s)



class TestSparePx(unittest.TestCase):
    def grid(self, p, dpi):
        f = dpi / 25.4
        gx = tileprint.tile_px(p, p.cols - 1, dpi, p.sheet[0]) + round((p.sheet[0] - 2 * p.margin) * f)
        gy = tileprint.tile_px(p, p.rows - 1, dpi, p.sheet[1]) + round((p.sheet[1] - 2 * p.margin) * f)
        return gx, gy, round(p.poster[0] * f), round(p.poster[1] * f)

    def test_adds_up_exactly(self):
        for dpi in tileprint.DPIS:
            for ov in (0.0, 1.0, 7.0, 10.0, 13.5):
                for mg in (3.0, 5.0, 8.0):
                    for po in ("a3", "a2", "a1"):
                        p = tileprint.make_plan(3000, 2121, po, "a4", overlap=ov, margin=mg)
                        (l, r), (t, b) = tileprint.spare_px(p, dpi)
                        gx, gy, px_, py_ = self.grid(p, dpi)
                        self.assertEqual(l + px_ + r, gx, (dpi, ov, mg, po))
                        self.assertEqual(t + py_ + b, gy, (dpi, ov, mg, po))
                        self.assertIn(r - l, (0, 1))                 # 割り切れない 1px は、いつも右
                        self.assertIn(b - t, (0, 1))                 # いつも下

    def test_odd_pixel_goes_right(self):
        p = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=1.0, margin=8.0)
        self.assertEqual(tileprint.spare_px(p, 150), ((416, 417), (266, 266)))

    def test_separate_rounding_was_off(self):
        # 左右を別々に丸めると 478px ずつ（956px）で、紙を並べた全体より 2px 足りなかった
        p = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=0.0, margin=3.0)
        f = 150 / 25.4
        self.assertEqual(2 * round(p.spare[0] * f), 956)
        self.assertEqual(tileprint.spare_px(p, 150)[0], (479, 479))

if __name__ == "__main__":
    unittest.main()
