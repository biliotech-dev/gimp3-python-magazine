# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import json
import unittest

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import action as A
from gpm_core.action import ActionError

BLUR = [{"name": "std-dev-x", "type": "double", "min": 0.0, "max": 1500.0},
        {"name": "std-dev-y", "type": "double", "min": 0.0, "max": 1500.0},
        {"name": "filter", "type": "choice", "choices": ["auto", "fir", "iir"]},
        {"name": "clip-extent", "type": "boolean"},
        {"name": "curve", "type": "other"}]
PIX = [{"name": "size-x", "type": "int", "min": 1, "max": 2147483647},
       {"name": "background", "type": "color"}]
SCHEMA = {"gegl:gaussian-blur": BLUR, "gegl:pixelize": PIX}
AVAIL = list(SCHEMA)


def good():
    s1, skipped = A.record_step("gegl:gaussian-blur", "ぼかし", 1.0, BLUR,
                                {"std-dev-x": 6.0, "std-dev-y": 6.0, "filter": "auto", "clip-extent": True, "curve": object()})
    s2, _ = A.record_step("gegl:pixelize", "モザイク", 0.5, PIX, {"size-x": 10, "background": (0.033, 0.133, 0.319, 1.0)})
    return A.make_action("test", [s1, s2]), skipped


class Record(unittest.TestCase):
    def test_record_and_roundtrip(self):
        act, skipped = good()
        self.assertEqual(skipped, ["curve"])
        self.assertEqual(act["steps"][1]["values"]["background"], "#336699FF")
        text = A.dump(act)
        back = A.load_text(text)
        steps = A.plan(back, AVAIL, SCHEMA.__getitem__)
        self.assertEqual(steps[0]["values"][0], ("std-dev-x", "double", 6.0))
        self.assertEqual(steps[1]["opacity"], 0.5)
        self.assertIn("#336699FF", "".join(A.describe(back)))

    def test_order(self):
        self.assertEqual(A.play_order(["c", "b", "a"]), ["a", "b", "c"])

    def test_naive_dump_fails(self):
        with self.assertRaises(TypeError):
            A.dump_naive({"value": object()})

    def test_empty_and_names(self):
        with self.assertRaises(ActionError):
            A.make_action("x", [])
        self.assertEqual(A.file_name("../ひみつ x"), "x.gpm-action.json")
        self.assertEqual(A.file_name("mosaic-blue"), "mosaic-blue.gpm-action.json")
        self.assertEqual(A.color_hex((0.0, 1.0, 2.0, 0.5)), "#00FFFF80")


class Load(unittest.TestCase):
    def setUp(self):
        self.text = A.dump(good()[0])

    def bad(self, text):
        with self.assertRaises(ActionError, msg=text[:80]):
            A.plan(A.load_text(text), AVAIL, SCHEMA.__getitem__)

    def mutate(self, f):
        d = json.loads(self.text)
        f(d)
        return json.dumps(d)

    def test_rejects(self):
        t = self.text
        self.bad(t.replace('"std-dev-x": 6.0', '"std-dev-x": NaN'))
        self.bad(t.replace('"std-dev-x": 6.0', '"std-dev-x": Infinity'))
        self.bad(t.replace('"std-dev-x": 6.0', '"std-dev-x": 1e400'))
        self.bad(t.replace('"std-dev-x": 6.0', '"std-dev-x": 6.0, "std-dev-x": 1'))
        self.bad(t + " " * A.MAX_BYTES)
        self.bad("[" * 100000 + "]" * 100000)
        self.bad("{")
        self.bad("[]")
        for f in (lambda d: d["steps"][0]["values"].update({"std-dev-x": 5000}),
                  lambda d: d["steps"][0]["values"].update({"std-dev-x": -1}),
                  lambda d: d["steps"][0]["values"].update({"std-dev-x": True}),
                  lambda d: d["steps"][0]["values"].update({"std-dev-x": "6"}),
                  lambda d: d["steps"][0]["values"].update({"std-dev": 6}),
                  lambda d: d["steps"][0]["values"].update({"filter": "bogus"}),
                  lambda d: d["steps"][0]["values"].update({"clip-extent": "false"}),
                  lambda d: d["steps"][0]["values"].update({"curve": 1}),
                  lambda d: d["steps"][0]["values"].update({"Std": 1}),
                  lambda d: d["steps"][0]["values"].update({"x": [1]}),
                  lambda d: d["steps"][1]["values"].update({"size-x": 1.5}),
                  lambda d: d["steps"][1]["values"].update({"background": "red"}),
                  lambda d: d["steps"][1]["values"].update({"background": "#336699"}),
                  lambda d: d["steps"][0].update({"op": "gegl:no-such"}),
                  lambda d: d["steps"][0].update({"op": "os.system"}),
                  lambda d: d["steps"][0].update({"title": "a\nb"}),
                  lambda d: d["steps"][0].update({"title": "a\u202eb"}),
                  lambda d: d["steps"][0].update({"title": "x" * 61}),
                  lambda d: d["steps"][0].update({"opacity": 2}),
                  lambda d: d["steps"][0].update({"opacity": True}),
                  lambda d: d["steps"][0].update({"extra": 1}),
                  lambda d: d.update({"version": 2}),
                  lambda d: d.update({"format": "other"}),
                  lambda d: d.update({"__class__": "x"}),
                  lambda d: d.update({"steps": d["steps"][:1] * 31}),
                  lambda d: d.update({"steps": []})):
            self.bad(self.mutate(f))

    def test_suggestions(self):
        try:
            A.plan(A.load_text(self.mutate(lambda d: d["steps"][1].update({"op": "gegl:pixelise"}))), AVAIL,
                   SCHEMA.__getitem__)
        except ActionError as e:
            self.assertIn("gegl:pixelize", str(e))
            self.assertIn("2 番目", str(e))
        try:
            A.plan(A.load_text(self.mutate(lambda d: d["steps"][0]["values"].update({"std-dev": 6}))), AVAIL,
                   SCHEMA.__getitem__)
        except ActionError as e:
            self.assertIn("std-dev-x", str(e))


if __name__ == "__main__":
    unittest.main()
