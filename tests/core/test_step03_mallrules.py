# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-50 モールごとの画像ルールの目安（GIMP なし）。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import mallrules as R
from gpm_core.mainimage import WHITE, edge_stats

ROOT = Path(__file__).resolve().parents[2]
RULES = (ROOT / "code" / "step03" / "gpm-mallcheck" / "malls.json").read_text(encoding="utf-8")


def one(key="x", **kw):
    m = {"label": "見本", "checked": "2026-11-19", "source": "https://example.com/rule"}
    m.update(kw)
    return json.dumps({"version": 1, "malls": {key: m}}, ensure_ascii=False)


class MallRulesTest(unittest.TestCase):
    def test_bundled(self):
        malls = R.parse_rules(RULES)
        self.assertEqual(list(malls), ["rakuten", "amazon_main"])
        r = malls["rakuten"]
        self.assertEqual((r.text_max_pct, r.grid, r.frame, r.background, r.animation), (20, 10, "none", "white_or_photo", False))
        self.assertEqual(malls["amazon_main"].max_long, 10000)
        with self.assertRaisesRegex(R.MallRuleError, "ありません"):
            R.pick(malls, "yahoo")

    def test_refuse(self):
        dup = '{"version": 1, "malls": {"x": {"label": "a", "label": "b", "checked": "2026-11-19", "source": "https://e.com"}}}'
        self.assertEqual(R.naive_load(dup)["malls"]["x"]["label"], "b")
        cases = [dup, one(text_max_pct="20"), one(text_max_pct=True), one(text_max_pct=120), one(grid=1),
                 one(frame="thin"), one(background="red"), one(source="http://e.com"), one(checked="11/19"),
                 one(key="Rakuten"), one(colour=1), one(min_long=2000, max_long=1000), one(label="a\u202eb"),
                 '{"version": 1, "malls": {}}', '{"version": 2, "malls": {"x": 1}}', "\ufeff{}", "x" * 40000]
        for c in cases:
            with self.assertRaises(R.MallRuleError, msg=c[:60]):
                R.parse_rules(c)

    def test_grid(self):
        w, h = 100, 50
        m = bytearray(w * h)
        for y in range(0, 6):
            for x in range(0, 12):
                m[y * w + x] = 255
        m[49 * w + 99] = 255
        cells = R.grid_cells(bytes(m), w, h, 10)
        self.assertEqual(cells, [(0, 0), (0, 1), (1, 0), (1, 1), (9, 9)])
        self.assertAlmostEqual(R.naive_text_pct(bytes(m)), 73 / 50)
        with self.assertRaises(R.MallRuleError):
            R.grid_cells(b"\0" * 10, 4, 4, 2)

    def test_band(self):
        red, white = b"\xd0\x02\x1b\xff", WHITE
        strips = [red * 20] * 3 + [white * 20] * 10
        self.assertEqual(R.side_band(strips, 6), ("band", 3, (26, 0, 3)))
        self.assertEqual(R.side_band([red * 20] * 8, 6)[0], "solid")
        self.assertEqual(R.side_band([white * 20] * 8, 6)[0], "none")
        mixed = (red * 10 + b"\x10\x80\x10\xff" * 10)
        self.assertEqual(R.side_band([mixed] * 3, 6)[0], "none")
        text_in_band = red * 14 + white * 6
        self.assertEqual(R.side_band([red * 20, text_in_band, red * 20, white * 20], 4), ("band", 3, (26, 0, 3)))
        self.assertEqual(R.naive_frame([b"\x10\x80\x10\xff" * 4, white * 4, white * 4, white * 4]), ["上"])
        self.assertEqual(R.frame_kind(["band"] * 4), "4 辺の枠")
        red_c, gray_c = (26, 0, 3), (17, 17, 17)
        self.assertEqual(R.settle_bands([("band", 213, red_c)] * 4, [1000] * 4), (["solid"] * 4, [213] * 4))
        self.assertEqual(R.settle_bands([("band", 8, gray_c)] * 4, [1000] * 4)[0], ["band"] * 4)
        mixed4 = [("band", 213, red_c)] * 3 + [("band", 213, gray_c)]
        self.assertEqual(R.settle_bands(mixed4, [1000] * 4)[0], ["band"] * 4)
        self.assertEqual(R.frame_kind(["none", "band", "none", "band"]), "L 字（下・右）")
        self.assertEqual(R.frame_kind(["none", "solid", "none", "none"]), "")

    def test_judge(self):
        malls = R.parse_rules(RULES)
        e = edge_stats(WHITE * 8)
        lines, bad = R.judge(malls["rakuten"], 1000, 1000, 24, 6.0, ["none", "band", "none", "none"], [0, 90, 0, 0],
                             e, "a.png", 1, 1)
        self.assertEqual(bad, 2)
        self.assertIn("× 文字の量：10×10 のマス目で 24 マス（24%。20% 以下が目安）・画素で数えると 6.0%", lines)
        self.assertIn("× 枠：帯状（下）。そろった色の帯（下 90px）", lines)
        e2 = edge_stats(b"\x50\x60\x70\xff" * 8)
        lines, bad = R.judge(malls["rakuten"], 1000, 1000, None, 0, ["none"] * 4, [0] * 4, e2, "a.gif", 3, 2)
        self.assertEqual(bad, 1)
        self.assertTrue(any(s.startswith("△ 背景") for s in lines))
        self.assertTrue(any(s.startswith("－ 文字の量") for s in lines))
        self.assertTrue(any("レイヤーが 3 枚の GIF" in s for s in lines))
        lines, bad = R.judge(malls["amazon_main"], 400, 300, 1, 0.1, ["solid"] * 4, [9] * 4, e2, "a.jpg", 1, 1)
        self.assertEqual(bad, 3)
        self.assertTrue(any("単色の地かもしれません" in s for s in lines))


    def test_recommend(self):
        rec = R.parse_rules(RULES)["rakuten"].recommend
        self.assertEqual((rec.min_side, rec.square), (700, True))
        self.assertTrue(rec.source.startswith("https://service.rms.rakuten.co.jp/"))
        self.assertTrue(R.recommend_line(rec, 1000, 1000).startswith("○"))
        self.assertTrue(R.recommend_line(rec, 600, 600).startswith("△"))
        self.assertTrue(R.recommend_line(rec, 1200, 1000).startswith("△"))
        self.assertIsNone(R.parse_rules(RULES)["amazon_main"].recommend)
        for bad, word in (({"min_side": 700, "square": True, "source": "http://x"}, "https://"),
                          ({"min_side": "700", "source": "https://x"}, "整数"),
                          ({"min_side": 700, "source": "https://x", "max": 1}, "知らない項目"),
                          ({"min_side": 700, "square": 1, "source": "https://x"}, "square")):
            d = json.loads(RULES)
            d["malls"]["rakuten"]["recommend"] = bad
            with self.assertRaises(R.MallRuleError) as cm:
                R.parse_rules(json.dumps(d, ensure_ascii=False))
            self.assertIn(word, str(cm.exception))

if __name__ == "__main__":
    unittest.main()
