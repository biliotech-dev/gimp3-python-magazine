# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-44 漫画のコマ割り（GIMP なし）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import komawari as K  # noqa: E402
from gpm_core.safety import ImageTooLargeError  # noqa: E402


class TestKoma(unittest.TestCase):
    def test_b5_rtl(self):
        p = K.plan("b5", 600, "2,1,3")
        self.assertEqual((p.width, p.height), (4441, 6213))          # (182+6)×(257+6)mm を 600dpi で
        self.assertEqual(p.trim.x, 71)                               # 3mm
        self.assertEqual([q.number for q in p.panels], [1, 2, 3, 4, 5, 6])
        self.assertGreater(p.panels[0].x, p.panels[1].x)             # コマ 1 は右
        self.assertGreater(p.panels[3].x, p.panels[4].x)
        self.assertGreater(p.panels[4].x, p.panels[5].x)
        self.assertEqual(p.panels[0].x + p.panels[0].w, p.inner.x + p.inner.w)
        side, tier = K.gaps(p)
        for g in side:
            self.assertAlmostEqual(K.mm_of(g, 600), 5.0, delta=K.mm_of(1, 600))
        for g in tier:
            self.assertAlmostEqual(K.mm_of(g, 600), 9.0, delta=K.mm_of(1, 600))
        self.assertEqual(p.notes, ())

    def test_ltr_and_heights(self):
        p = K.plan("b4", 300, "3,2", heights="1,2", rtl=False)
        self.assertLess(p.panels[0].x, p.panels[1].x)
        self.assertAlmostEqual(p.panels[3].h / p.panels[0].h, 2, delta=0.01)
        self.assertEqual(p.inner.w, round(180 * 300 / 25.4))
        self.assertIn("左上", K.summary("b4", p, 3))

    def test_toukou(self):
        p = K.plan("toukou", 600, "1,2,2", bleed_mm=3)          # 投稿用は塗り足しの欄を使わない（10mm）
        self.assertEqual((p.width, p.height), (6071, 8598))      # B4 の原稿用紙 257×364mm
        self.assertAlmostEqual(K.mm_of(p.trim.w, 600), 220, delta=0.05)
        self.assertAlmostEqual(K.mm_of(p.trim.h, 600), 310, delta=0.05)
        self.assertAlmostEqual(K.mm_of(p.bleed_box.w, 600), 240, delta=0.05)
        self.assertAlmostEqual(K.mm_of(p.inner.w, 600), 180, delta=0.05)
        self.assertAlmostEqual(K.mm_of(p.inner.h, 600), 270, delta=0.05)
        for a, b in ((p.trim, p.inner), (p.bleed_box, p.trim)):  # 真ん中にある
            self.assertLessEqual(abs((a.x + a.w / 2) - (b.x + b.w / 2)), 1)
            self.assertLessEqual(abs((a.y + a.h / 2) - (b.y + b.h / 2)), 1)
        self.assertIn("仕上がり 220×310mm・塗り足し 10mm", K.summary("toukou", p, 3))
        b4 = K.plan("b4", 600, "1")
        self.assertEqual((b4.width, b4.height), (6213, 8740))    # 仕上がり B4 の本
        self.assertIn("このツールの目安", b4.notes[0])

    def test_ring_inside(self):
        p = K.plan("b5", 300, "1")
        q = p.panels[0]
        r = K.ring(q, p.line)
        self.assertEqual(len(r), 4)
        self.assertEqual((r[0].x, r[0].y, r[0].w), (q.x, q.y, q.w))   # 外の辺はコマの四角と同じ
        self.assertEqual(r[3].x + r[3].w, q.x + q.w)
        i = K.inside(q, p.line)
        self.assertEqual(i.w, q.w - 2 * p.line)

    def test_notes(self):
        p = K.plan("b5", 300, "3,3,3", bleed_mm=0, side_gap_mm=9, tier_gap_mm=5)
        joined = "\n".join(p.notes)
        for w in ("9 コマ", "300dpi", "左右の間隔", "塗り足しが 0mm"):
            self.assertIn(w, joined)

    def test_refuse(self):
        bad = [dict(key="a3"), dict(rows="5"), dict(rows="1,1,1,1,1,1,1"), dict(rows="4,4,4,1"),
               dict(rows="2;rm"), dict(rows="1,,2"), dict(rows="1,2,"), dict(rows=""), dict(rows="2,1", heights="1"), dict(dpi=1200),
               dict(bleed_mm=6), dict(line_mm=0), dict(side_gap_mm=float("nan")), dict(rows="0"),
               dict(inner_mm=(300, 200)), dict(rows="4,4,4", tier_gap_mm=20, inner_mm=(60, 60))]
        for b in bad:
            kw = dict(key="b5", dpi=600, rows="2,1")
            kw.update(b)
            with self.assertRaises(K.KomaError, msg=str(b)):
                K.plan(**kw)

    def test_parse(self):
        self.assertEqual(K.parse_counts("2、1 3", "x", 1, 4), [2, 1, 3])
        self.assertEqual(K.parse_counts("１，２", "x", 1, 4), [1, 2])     # 全角は半角に直して読む
        with self.assertRaises(K.KomaError) as cm:
            K.parse_counts("1,,2", "x", 1, 4)
        self.assertIn("空き", str(cm.exception))
        with self.assertRaises(K.KomaError):
            K.parse_counts("2," * 20 + "1", "x", 1, 4)
        self.assertTrue(issubclass(ImageTooLargeError, Exception))


if __name__ == "__main__":
    unittest.main()
