# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-25（目標の容量に収める書き出し）の探し方のテスト。GIMP なしで動く。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import kbfit as K  # noqa: E402
from gpm_core.kbfit import FitError  # noqa: E402

# GIMP 3.2.8 で 1200x750px の作り物の写真を JPEG にしたときの大きさ（テストのログから）
SIZES = {50: 46206, 51: 46206, 52: 47479, 55: 49994, 61: 55714, 73: 73076, 79: 86165, 80: 90108,
         82: 96597, 83: 100749, 84: 103770, 85: 108698, 90: 136632, 95: 195996, 100: 529089}


def table(q):
    if q in SIZES:
        return SIZES[q]
    ks = sorted(SIZES)
    lo = max(k for k in ks if k <= q)
    hi = min(k for k in ks if k >= q)
    return SIZES[lo] + (SIZES[hi] - SIZES[lo]) * (q - lo) // (hi - lo)


class Units(unittest.TestCase):
    def test_target(self):
        self.assertEqual(K.target_bytes(100), 100_000)
        self.assertEqual(K.target_bytes(100, "1024"), 102_400)
        for bad in (4, 50001, 1.5, True, "100"):
            with self.assertRaises(FitError):
                K.target_bytes(bad)
        with self.assertRaises(FitError):
            K.target_bytes(100, "1000000")

    def test_text(self):
        self.assertEqual(K.kb_text(100749), "100,749 バイト（100.7KB／98.4KiB）")

    def test_min_quality(self):
        self.assertEqual(K.check_min_quality(50), 50)
        for bad in (9, 96, 50.0, False):
            with self.assertRaises(FitError):
                K.check_min_quality(bad)


class Search(unittest.TestCase):
    def test_binary(self):
        q, tried = K.search(table, 100_000, 50)
        self.assertEqual(q, 82)
        self.assertLessEqual(len(tried), 7)
        self.assertEqual(K.search(table, 102_400, 50)[0], 83)

    def test_naive(self):
        q, tried = K.search_naive(table, 100_000)
        self.assertEqual(q, 80)
        self.assertEqual([t[0] for t in tried], [100, 95, 90, 85, 80])
        self.assertEqual(K.search_naive(lambda q: 10 ** 9, 100)[0], None)

    def test_not_fit(self):
        q, tried = K.search(table, 30_000, 50)
        self.assertIsNone(q)
        self.assertIn(50, dict(tried))

    def test_all_fit(self):
        self.assertEqual(K.search(table, 10 ** 9, 50)[0], 95)

    def test_try_limit(self):
        calls = []

        def f(q):
            calls.append(q)
            return q
        K.search(f, 60, 10)
        self.assertLessEqual(len(calls), K.MAX_TRIES)

    def test_cache(self):
        calls = []

        def f(q):
            calls.append(q)
            return q * 1000
        K.search(f, 50_000, 50)
        self.assertEqual(len(calls), len(set(calls)))


class Misc(unittest.TestCase):
    def test_suggest(self):
        self.assertEqual(K.suggest_width(1200, 46206, 30_000), 870)
        self.assertEqual(K.suggest_width(1200, 10_000, 30_000), 1200)
        self.assertEqual(K.suggest_width(1200, 0, 30_000), 1200)
        self.assertGreaterEqual(K.suggest_width(100, 10 ** 9, 1000), 16)

    def test_names(self):
        self.assertEqual(K.output_name("photo", "jpeg", 100), "photo-100KB.jpg")
        self.assertEqual(K.output_name("photo", "webp", 20), "photo-20KB.webp")

    def test_describe(self):
        t = K.describe("jpeg", 82, 96597, 100_000, "1000", 6)
        self.assertIn("1KB＝1000 バイトで 100,000 バイト", t)
        self.assertIn("6 回", t)


if __name__ == "__main__":
    unittest.main()
