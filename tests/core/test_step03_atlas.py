# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-57 スプライトシート（GIMP なし）。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import atlas as A


def sp(name, tw, th, sw=64, sh=64, tx=0, ty=0):
    return A.Sprite(name, sw, sh, tx, ty, tw, th)


class Atlas(unittest.TestCase):
    def test_names(self):
        A.check_names(["歩く1", "歩く2"])
        for bad in ([], ["a", "a"], [" "], ["a\u202eb"], ["x" * 101]):
            with self.assertRaises(A.AtlasError):
                A.check_names(bad)

    def test_trim(self):
        a = bytearray(10 * 6)
        for y in range(2, 4):
            for x in range(3, 7):
                a[y * 10 + x] = 255
        self.assertEqual(A.trim_box(bytes(a), 10, 6, True), (3, 2, 4, 2))
        self.assertEqual(A.trim_box(bytes(a), 10, 6, False), (0, 0, 10, 6))
        self.assertIsNone(A.trim_box(bytes(60), 10, 6, True))
        with self.assertRaises(A.AtlasError):
            A.trim_box(b"\0", 2, 2, True)

    def test_pack(self):
        s = [sp("a", 30, 40), sp("b", 50, 20), sp("c", 30, 40)]
        places, W, H = A.pack(s, 2, 100)
        self.assertEqual([p.sprite.name for p in places], ["a", "b", "c"])
        boxes = [(p.x, p.y, p.x + p.sprite.tw, p.y + p.sprite.th) for p in places]
        for i, a in enumerate(boxes):                    # 重ならず、あいだが 2px 以上
            for b in boxes[i + 1:]:
                self.assertTrue(a[2] + 2 <= b[0] or b[2] + 2 <= a[0] or a[3] + 2 <= b[1] or b[3] + 2 <= a[1])
            self.assertTrue(a[0] >= 2 and a[1] >= 2 and a[2] + 2 <= W and a[3] + 2 <= H)
        self.assertEqual((W, H), (66, 66))
        _, W2, H2 = A.pack(s, 2, 128, pot=True)
        self.assertEqual((W2, H2), (128, 64))
        self.assertEqual(A.pack(s, 2, 100), A.pack(s, 2, 100))
        for bad in ((s, 17, 100), (s, True, 100), ([sp("big", 99, 10)], 2, 100), ([sp(str(i), 60, 60) for i in range(5)], 2, 128)):
            with self.assertRaises(A.AtlasError):
                A.pack(*bad)

    def test_json(self):
        s = [sp("歩く\"1", 30, 40, tx=10, ty=5), sp("b", 64, 64)]
        places, W, H = A.pack(s, 2, 256)
        text = A.to_json(places, W, H, "a.png", "0.102.0")
        d = json.loads(text)
        self.assertEqual(d["frames"]["歩く\"1"]["spriteSourceSize"], {"x": 10, "y": 5, "w": 30, "h": 40})
        self.assertTrue(d["frames"]["歩く\"1"]["trimmed"])
        self.assertFalse(d["frames"]["b"]["trimmed"])
        self.assertEqual(A.load(text), {"frames": 2, "w": W, "h": H})
        with self.assertRaises(ValueError):
            json.loads(A.naive_concat(places))
        dup = [sp("x", 10, 10), sp("x", 20, 20)]
        p2, _, _ = A.pack([dup[0], sp("y", 20, 20)], 0, 64)
        self.assertEqual(len(json.loads(A.naive_json([p2[0], A.Place(dup[1], 0, 0)]))["frames"]), 1)

    def test_validate_bad(self):
        good = json.loads(A.to_json(A.pack([sp("a", 10, 10)], 2, 64)[0], 14, 14, "a.png", "v"))
        cases = []
        for path, val in ((("meta", "image"), "../x.png"), (("meta", "size", "w"), True), (("frames", "a", "frame", "x"), 10),
                          (("frames", "a", "frame", "w"), -1), (("frames", "a", "spriteSourceSize", "x"), 60)):
            d = json.loads(json.dumps(good))
            t = d
            for k in path[:-1]:
                t = t[k]
            t[path[-1]] = val
            cases.append(d)
        cases += [{"frames": {}, "meta": good["meta"]}, {**good, "extra": 1}, []]
        for d in cases:
            with self.assertRaises(A.AtlasError):
                A.validate(d)
        for text in ("{", "__import__('os')", "x" * 5_000_001):
            with self.assertRaises(A.AtlasError):
                A.load(text)


if __name__ == "__main__":
    unittest.main()
