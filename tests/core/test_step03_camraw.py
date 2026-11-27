# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import unittest

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import camraw as C


class Check(unittest.TestCase):
    def test_defaults_and_range(self):
        self.assertEqual(C.check({}), {n: 0.0 for n in C.NAMES})
        with self.assertRaises(C.CamRawError):
            C.check({"exposure": 4.5})
        with self.assertRaises(C.CamRawError):
            C.check({"vibrance": float("nan")})
        with self.assertRaises(C.CamRawError):
            C.check({"clarity": 10})
        with self.assertRaises(C.CamRawError):
            C.check({"exposure": True})


class Plan(unittest.TestCase):
    def test_zero_adds_nothing(self):
        self.assertEqual(C.plan({}), [])

    def test_order(self):
        steps = C.plan({"vibrance": 20, "shadows": 50, "whites": -100, "exposure": 1, "temperature": 30})
        self.assertEqual([s[0] for s in steps], ["gegl:color-temperature", "gegl:exposure", "gegl:levels",
                                                 "gimp:levels", "gegl:vibrance"])
        self.assertEqual(steps[2][2], {"in-high": 2.0})
        self.assertEqual(steps[3][2], {"gamma": 1.4142})
        self.assertTrue(all(C.is_ours(s[1]) for s in steps))

    def test_whites_and_shadows_mapping(self):
        self.assertEqual(C.white_point(0), 1.0)
        self.assertEqual(C.white_point(100), 0.5)
        self.assertEqual(C.gamma(-100), 0.5)

    def test_temperature_direction(self):
        self.assertEqual(C.temperature_k(0), 6500.0)
        self.assertGreater(C.temperature_k(30), 6500.0)        # 暖かく＝なりたい色温度を高く
        self.assertAlmostEqual(C.temperature_k(100), 9750.0)
        self.assertAlmostEqual(C.temperature_k(-100), 6500 / 1.5)

    def test_is_ours(self):
        self.assertTrue(C.is_ours("GPM Camera Raw：露光量"))
        self.assertFalse(C.is_ours("私の露出"))
        self.assertFalse(C.is_ours("GPM Camera Rawの練習"))


if __name__ == "__main__":
    unittest.main()
