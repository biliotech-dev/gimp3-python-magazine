# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-9・1-10 の共通部品（gpm_core.sns）のテスト（GIMP なしで動く）。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import sns  # noqa: E402
from gpm_core.safety import ImageTooLargeError  # noqa: E402

SAFE_RECIPE = REPO / "code" / "step01" / "gpm-safe-area" / "recipes" / "example-custom.json"
GRID_RECIPE = REPO / "code" / "step01" / "gpm-grid-split" / "recipes" / "example-gap.json"


def preset_json(**over):
    p = {"id": "a", "label": "a", "canvas": [1080, 1920], "unit": "px",
         "safe": {"top": 100, "bottom": 200, "left": 10, "right": 20}}
    p.update(over)
    return json.dumps({"version": 1, "presets": [p]})


class PresetTest(unittest.TestCase):
    def test_builtin_have_https_sources(self):
        for p in sns.BUILTIN_PRESETS.values():
            self.assertTrue(p.source.startswith("https://"), p.id)

    def test_instagram_story_ad(self):
        p = sns.BUILTIN_PRESETS["instagram-stories-ad"]
        self.assertEqual(sns.safe_rect(1080, 1920, p), (65, 269, 950, 979))
        self.assertEqual(sns.safe_rect(1440, 2560, p), (87, 359, 1266, 1305))

    def test_youtube_banner_centered(self):
        p = sns.BUILTIN_PRESETS["youtube-banner"]
        self.assertEqual(sns.safe_rect(2048, 1152, p), (407, 407, 1234, 338))

    def test_note_header(self):
        p = sns.BUILTIN_PRESETS["note-site-header"]
        self.assertEqual(sns.safe_rect(1920, 640, p), (320, 0, 1280, 640))

    def test_ratio(self):
        p = sns.BUILTIN_PRESETS["instagram-stories-ad"]
        self.assertFalse(sns.ratio_differs(1080, 1920, p))
        self.assertTrue(sns.ratio_differs(1080, 1350, p))

    def test_outside_and_bands(self):
        rect = (65, 269, 950, 979)
        self.assertEqual(sns.outside_sides((300, 262, 97, 55), rect), ["上"])
        self.assertEqual(sns.outside_sides((303, 276, 97, 30), rect), [])
        self.assertEqual(sorted(sns.outside_sides((0, 0, 1080, 1920), rect)), sorted(["上", "下", "左", "右"]))
        b = sns.bands(1080, 1920, rect)
        self.assertEqual(sum(w * h for _, _, _, w, h in b), 1080 * 1920 - 950 * 979)  # 重ならない

    def test_bands_skip_empty(self):
        p = sns.BUILTIN_PRESETS["note-site-header"]
        self.assertEqual(len(sns.bands(1920, 640, sns.safe_rect(1920, 640, p))), 2)


class SafeRecipeTest(unittest.TestCase):
    def test_example_loads(self):
        presets = sns.load_safe_recipe_file(SAFE_RECIPE)
        p = sns.pick_preset(presets, "")
        self.assertEqual(p.id, "my-vertical")
        self.assertEqual(sns.safe_rect(1080, 1920, p), (87, 288, 831, 1056))

    def test_px(self):
        p = sns.pick_preset(sns.load_safe_recipe_text(preset_json()), "a")
        self.assertEqual(sns.safe_rect(540, 960, p), (5, 50, 525, 810))   # 縦横それぞれの比率で縮める

    def test_rejects(self):
        bad = [
            "[1, 2]",
            '{"version": 2, "presets": []}',
            '{"version": 1, "presets": []}',
            '{"version": 1, "version": 1, "presets": []}',
            preset_json(id="A B"),
            preset_json(id="../x"),
            preset_json(unit="cm"),
            preset_json(canvas=[0, 100]),
            preset_json(canvas=[1080.0, 1920]),
            preset_json(source="http://example.com/"),
            preset_json(source="javascript:alert(1)"),
            preset_json(exec="rm -rf /"),
            preset_json(safe={"top": "1920*0.14", "bottom": 0, "left": 0, "right": 0}),
            preset_json(safe={"top": True, "bottom": 0, "left": 0, "right": 0}),
            preset_json(safe={"top": 0, "bottom": 0, "left": 0}),
            preset_json(safe={"top": 1000, "bottom": 920, "left": 0, "right": 0}),
            preset_json(unit="percent", safe={"top": 60, "bottom": 50, "left": 0, "right": 0}),
            preset_json(label="x" * 61),
            preset_json().replace("100", "NaN"),
            preset_json().replace("100", "Infinity"),
            "{" + " " * 70000 + "}",
        ]
        for text in bad:
            with self.assertRaises(ValueError, msg=text[:80]):
                sns.load_safe_recipe_text(text)

    def test_too_many_presets(self):
        ps = [{"id": f"p{i}", "label": "x", "canvas": [100, 100], "unit": "px",
               "safe": {"top": 0, "bottom": 0, "left": 0, "right": 0}} for i in range(21)]
        with self.assertRaises(ValueError):
            sns.load_safe_recipe_text(json.dumps({"version": 1, "presets": ps}))

    def test_duplicate_id(self):
        p = json.loads(preset_json())["presets"][0]
        with self.assertRaises(ValueError):
            sns.load_safe_recipe_text(json.dumps({"version": 1, "presets": [p, p]}))

    def test_pick(self):
        p = json.loads(preset_json())["presets"][0]
        q = dict(p, id="b")
        presets = sns.load_safe_recipe_text(json.dumps({"version": 1, "presets": [p, q]}))
        self.assertEqual(sns.pick_preset(presets, "b").id, "b")
        with self.assertRaises(ValueError):
            sns.pick_preset(presets, "")        # 2つ以上あるときは id が必要
        with self.assertRaises(ValueError):
            sns.pick_preset(presets, "zzz")

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            link = Path(d) / "link.json"
            os.symlink(SAFE_RECIPE, link)
            with self.assertRaises(ValueError):
                sns.load_safe_recipe_file(link)


class GridTest(unittest.TestCase):
    def test_builtin(self):
        spec = sns.BUILTIN_GRIDS["3x4"]
        self.assertEqual(sns.sheet_size(spec), (3240, 4320))
        self.assertEqual(sns.sheet_size(sns.with_rows(sns.BUILTIN_GRIDS["1x1"], 2)), (3240, 2160))

    def test_posting_order(self):
        t = sns.tiles(sns.BUILTIN_GRIDS["3x4"])
        self.assertEqual(t[0], (1, 3, 3, 2160, 2880))     # 右下から
        self.assertEqual(t[-1], (9, 1, 1, 0, 0))          # 左上が最後
        self.assertEqual([x[0] for x in t], list(range(1, 10)))

    def test_gap_recipe(self):
        spec = sns.load_grid_recipe_file(GRID_RECIPE)
        self.assertEqual(sns.sheet_size(spec), (3264, 4344))
        self.assertEqual(sns.tiles(spec)[0][3:], (2184, 2904))

    def test_crop_box(self):
        self.assertEqual(sns.crop_box(4000, 3000, 3240, 4320), (875, 0, 2250, 3000))
        self.assertEqual(sns.crop_box(900, 1200, 3240, 4320), (0, 0, 900, 1200))
        self.assertEqual(sns.crop_box(1000, 3000, 3240, 3240), (0, 1000, 1000, 1000))

    def test_with_rows_limits(self):
        with self.assertRaises(ValueError):
            sns.with_rows(sns.BUILTIN_GRIDS["3x4"], 0)
        with self.assertRaises(ValueError):
            sns.with_rows(sns.BUILTIN_GRIDS["3x4"], 11)

    def test_grid_rejects(self):
        for text in ['{"version":1,"tile":[99,1440]}', '{"version":1,"tile":[1080,1440],"rows":11}',
                     '{"version":1,"tile":[1080,1440],"columns":7}', '{"version":1,"tile":[1080,1440],"gap":201}',
                     '{"version":1,"tile":[1080,1440],"gap":-1}', '{"version":1,"tile":[1080.5,1440]}',
                     '{"version":1,"tile":[1080,NaN]}', '{"version":1,"tile":[1080,1440],"cmd":"x"}',
                     '{"version":1,"tile":[1080,1440],"rows":3,"rows":4}', '{"tile":[1080,1440]}']:
            with self.assertRaises(ValueError, msg=text):
                sns.load_grid_recipe_text(text)

    def test_grid_too_large(self):
        with self.assertRaises(ImageTooLargeError):
            sns.load_grid_recipe_text('{"version":1,"tile":[4000,4000],"columns":6,"rows":10}')


if __name__ == "__main__":
    unittest.main()
