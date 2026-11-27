# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import syncset as S  # noqa: E402


class TestSyncSet(unittest.TestCase):
    def test_pick(self):
        self.assertEqual(S.parse_pick("", 3), [0, 1, 2])
        self.assertEqual(S.parse_pick("1,3", 3), [0, 2])
        self.assertEqual(S.parse_pick("３、１", 3), [0, 2])
        self.assertEqual(S.parse_pick("2-3", 3), [1, 2])
        self.assertEqual(S.parse_pick("1 1", 3), [0])
        for bad in ("0", "4", "a", "1;2", "3-1", "1-", "100"):
            with self.assertRaises(S.SyncError):
                S.parse_pick(bad, 3)
        with self.assertRaises(S.SyncError):
            S.parse_pick("", 0)
        with self.assertRaises(S.SyncError):
            S.parse_pick("", 31)

    def test_titles_and_replace(self):
        self.assertEqual(S.synced_title("露光量"), "同期：露光量")
        self.assertEqual(S.synced_title("同期：露光量"), "同期：露光量")
        self.assertEqual(S.synced_title(""), "同期：フィルター")
        self.assertEqual(S.removable(["同期：露光量", "自分でかけたぼかし", "同期：色温度"]), [0, 2])
        self.assertEqual(S.check_mode("replace"), "replace")
        with self.assertRaises(S.SyncError):
            S.check_mode("merge")

    def test_targets(self):
        L = lambda g=False, n=False: {"name": "写真", "group": g, "nested": n}   # noqa: E731
        ims = [{"id": 1, "name": "手本", "layers": [L()]},
               {"id": 2, "name": "A", "layers": [L()]},
               {"id": 3, "name": "B", "layers": [L(), L()]},
               {"id": 4, "name": "C", "layers": [L(g=True)]},
               {"id": 5, "name": "D", "layers": [L(n=True)]},
               {"id": 6, "name": "E", "layers": []}]
        ok, skipped = S.choose_targets(ims, 1)
        self.assertEqual([i["id"] for i in ok], [2])
        self.assertEqual(len(skipped), 4)
        self.assertIn("選んだレイヤー 2 個", skipped[0])
        with self.assertRaises(S.SyncError):
            S.choose_targets([{"id": i, "name": str(i), "layers": [L()]} for i in range(52)], 0)

    def test_locks_size_and_labels(self):
        L = lambda locked=False: {"name": "写真", "group": False, "nested": False, "locked": locked}   # noqa: E731
        ims = [{"id": 2, "name": "A", "size": (100, 100), "layers": [L(True)]},
               {"id": 3, "name": "B", "size": (20000, 20000), "layers": [L()]},
               {"id": 4, "name": "C", "size": (100, 100), "layers": [L()]}]
        ok, skipped = S.choose_targets(ims, 1)
        self.assertEqual([i["id"] for i in ok], [4])
        self.assertIn("内容をロック", skipped[0])
        self.assertIn("大きすぎる", skipped[1])
        self.assertEqual(S.label("/home/u/A/same.xcf", 7), "/home/u/A/same.xcf（ID 7）")
        self.assertEqual(S.label(None, 3), "保存していない画像（ID 3）")
        long = S.label("/" + "a" * 300 + "/x.xcf", 1)
        self.assertTrue(long.startswith("…") and long.endswith("x.xcf（ID 1）"))

    def test_preview_binding(self):
        t = [{"id": 2, "path": "/p/a.xcf", "layer_id": 9}]
        rec = S.preview_record(1, 5, [0, 1], "replace", ["同期：露光量"], t)
        self.assertEqual(S.preview_mismatch(rec, rec), [])
        self.assertIn("見るだけの記録がありません", S.preview_mismatch(None, rec)[0])
        more = S.preview_record(1, 5, [0, 1], "replace", ["同期：露光量"], t + [{"id": 8, "path": "/p/b.xcf", "layer_id": 3}])
        self.assertEqual(S.preview_mismatch(rec, more), ["見るだけの一覧になかった写す先：/p/b.xcf（ID 8）"])
        moved = S.preview_record(1, 2, [0], "add", ["露光量"], [{"id": 7, "path": "/p/a.xcf", "layer_id": 30}])
        base = S.preview_record(1, 2, [0], "add", ["露光量"], [{"id": 7, "path": "/p/a.xcf", "layer_id": 21}])
        self.assertEqual(S.preview_mismatch(base, moved), ["/p/a.xcf（ID 7）の写すレイヤーが、見るだけのときと変わりました（レイヤー ID 21 → 30）"])
        other = S.preview_record(1, 5, [0], "add", ["同期：露光量"], t)
        self.assertEqual(len(S.preview_mismatch(rec, other)), 2)
        self.assertIn("読めません", S.preview_mismatch("{", rec)[0])


if __name__ == "__main__":
    unittest.main()
