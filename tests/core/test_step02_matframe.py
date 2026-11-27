# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-15（額装プレビュー）の計算のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import matframe  # noqa: E402


class TestPlan(unittest.TestCase):
    def test_default(self):
        p = matframe.make_plan(3600, 2700)
        self.assertTrue(p.landscape)
        self.assertEqual((p.frame_w, p.frame_h), (305.0, 254.0))
        self.assertAlmostEqual(p.win_w, 225.0)
        self.assertAlmostEqual(p.win_h, 168.75)
        self.assertAlmostEqual(p.print_w, 231.0)
        top, bottom, left, right = p.mats
        self.assertAlmostEqual(left, 40.0)
        self.assertAlmostEqual(top, bottom)
        self.assertEqual(matframe.notes(p, 3600, 2700), [])

    def test_keeps_ratio_and_min_mat(self):
        for w, h in ((3600, 2700), (2700, 3600), (2400, 800), (1000, 1000), (800, 3000)):
            for key in ("6giri", "4giri", "dai4giri", "a4", "a3"):
                for bottom in (False, True):
                    p = matframe.make_plan(w, h, key, mat=30.0, bottom=bottom)
                    self.assertAlmostEqual(p.win_w / p.win_h, w / h)
                    t, b, l, r = p.mats
                    self.assertGreaterEqual(min(t, l, r) + 1e-9, 30.0)
                    self.assertAlmostEqual(l, r)
                    self.assertAlmostEqual(b, t * (1.2 if bottom else 1.0))

    def test_orientation(self):
        self.assertFalse(matframe.make_plan(2700, 3600).landscape)
        p = matframe.make_plan(3600, 2700, orient="portrait")
        self.assertFalse(p.landscape)
        self.assertTrue(any("向きがちがいます" in t for t in matframe.notes(p, 3600, 2700)))

    def test_custom_and_paper_4giri(self):
        p = matframe.make_plan(3600, 2700, "custom", custom_w=542.0, custom_h=382.0)
        self.assertEqual((p.frame_w, p.frame_h), (542.0, 382.0))
        self.assertEqual(p.label, "382x542mm")
        with self.assertRaises(matframe.MatFrameError):
            matframe.make_plan(3600, 2700, "custom")

    def test_notes(self):
        p = matframe.make_plan(2400, 800)
        self.assertTrue(any("上下のマットが広く" in t for t in matframe.notes(p, 2400, 800)))
        p = matframe.make_plan(800, 600)
        self.assertTrue(any("88dpi" in t for t in matframe.notes(p, 800, 600)))
        p = matframe.make_plan(3600, 2700, overlap=0.0)
        self.assertTrue(any("0mm" in t for t in matframe.notes(p, 3600, 2700)))

    def test_edges_add_up(self):
        for key in matframe.FRAMES:
            if key == "custom":
                continue
            for long_px in matframe.PREVIEWS:
                for bottom in (False, True):
                    for w, h in ((3600, 2700), (2400, 800), (1234, 987)):
                        p = matframe.make_plan(w, h, key, mat=37.3, border=17.7, bottom=bottom)
                        e = matframe.edges_px(p, long_px)
                        self.assertEqual(max(e["size"]), long_px)
                        m, win, ph = e["mat"], e["win"], e["photo"]
                        self.assertTrue(m[0] < win[0] and win[2] < m[2] and m[1] < win[1] and win[3] < m[3])
                        self.assertTrue(ph[0] <= win[0] and win[2] <= ph[2])
                        self.assertEqual((win[0] - m[0]) + (win[2] - win[0]) + (m[2] - win[2]), m[2] - m[0])

    def test_refuse(self):
        E = matframe.MatFrameError
        with self.assertRaises(E):
            matframe.make_plan(3600, 2700, "6giri", mat=120.0)
        with self.assertRaises(E):
            matframe.make_plan(12001, 10)
        with self.assertRaises(E):
            matframe.make_plan(3600, 2700, overlap=11.0)
        with self.assertRaises(E):
            matframe.make_plan(3600, 2700, mat=True)
        with self.assertRaises(E):
            matframe.make_plan(3600, 2700, frame="b2")
        with self.assertRaises(E):
            matframe.edges_px(matframe.make_plan(3600, 2700), 1000)
        with self.assertRaises(E):
            matframe.check_color("white")

    def test_out_name(self):
        self.assertEqual(matframe.out_name("photo"), "photo-frame.png")
        self.assertEqual(matframe.out_name(None), "frame.png")
        self.assertNotIn("/", matframe.out_name("../x"))


if __name__ == "__main__":
    unittest.main()
