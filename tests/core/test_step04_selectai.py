# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ4-2〜4-5 選択の手元計算のテスト（GIMP なしで動く）。AI のモデルは使わない
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import selectai as S  # noqa: E402


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, 255))
    return bytes(px)


class TestSelectAi(unittest.TestCase):
    def test_box_and_click(self):
        w, h = 80, 60
        img = blit(solid(w, h, (200, 200, 200)), w, h, 20, 15, 30, 25, (200, 30, 30))
        box = (16, 12, 38, 32)
        naive = S.naive_box_mask(w, h, box)
        good = S.box_object_mask(img, w, h, box)
        n_naive, b_naive = S.counts(naive, w, h)
        n_good, b_good = S.counts(good, w, h)
        self.assertGreater(n_naive, n_good)
        self.assertGreater(n_good, 30 * 25 * 8 // 10)
        # 囲みのすみ（背景）は残らない
        self.assertLess(good[(12) * w + 16], 40)
        click_n, _ = S.counts(S.naive_click_mask(w, h, 35, 27), w, h)
        self.assertEqual(click_n, 1)
        grown, box2 = S.counts(S.click_object_mask(img, w, h, 35, 27), w, h)
        self.assertGreater(grown, 100)
        self.assertIsNotNone(box2)

    def test_sky(self):
        w, h = 80, 60
        img = solid(w, h, (40, 120, 40))
        img = blit(img, w, h, 0, 0, 80, 28, (160, 190, 230))
        img = blit(img, w, h, 20, 40, 20, 15, (80, 110, 230))  # 下の青い服
        naive = S.naive_sky_mask(img, w, h)
        good = S.sky_mask(img, w, h)
        # 服のまん中は、naive では残り、正しい方では残らない
        mid = 47 * w + 30
        self.assertEqual(naive[mid], 255)
        self.assertEqual(good[mid], 0)
        self.assertGreater(S.counts(good, w, h)[0], 80 * 20)
        self.assertEqual(good[5 * w + 10], 255)

    def test_matte(self):
        w, h = 40, 40
        img = solid(w, h, (220, 220, 220))
        img = blit(img, w, h, 10, 10, 16, 16, (20, 20, 20))
        # ふちに、前景と背景の中間色
        img = blit(img, w, h, 8, 8, 20, 2, (120, 120, 120))
        img = blit(img, w, h, 8, 26, 20, 2, (120, 120, 120))
        rough = S.naive_box_mask(w, h, (8, 8, 20, 20))
        fine = S.refine_matte(img, rough, w, h, 2, 6)
        feath = S.naive_feather(rough, w, h, 6)
        # 核の黒は残り、遠い背景は残らない
        self.assertEqual(fine[16 * w + 16], 255)
        self.assertEqual(fine[1 * w + 1], 0)
        self.assertGreater(feath[5 * w + 5], 0)  # 均一なぼかしは、四角の外まで薄く残る
        self.assertEqual(fine[5 * w + 5], 0)

    def test_parts(self):
        w, h = 60, 80
        img = solid(w, h, (200, 200, 200))
        img = blit(img, w, h, 20, 5, 20, 16, (120, 70, 40))    # 髪
        img = blit(img, w, h, 22, 21, 16, 16, (210, 160, 130))  # 肌
        img = blit(img, w, h, 18, 37, 24, 30, (30, 60, 180))    # 服
        parts = S.parts_masks(img, w, h)
        person = S.naive_person_mask(img, w, h)
        nh, _ = S.counts(parts["hair"], w, h)
        ns, _ = S.counts(parts["skin"], w, h)
        nc, _ = S.counts(parts["clothes"], w, h)
        np, _ = S.counts(person, w, h)
        self.assertGreater(nh, 200)
        self.assertGreater(ns, 150)
        self.assertGreater(nc, 400)
        self.assertGreater(np, nh + ns)  # 人物1枚は、部位を足した側に近いが大きい
        # 髪のマスクのまん中は髪、服ではない
        self.assertEqual(parts["hair"][12 * w + 30], 255)
        self.assertEqual(parts["clothes"][12 * w + 30], 0)
        self.assertEqual(parts["clothes"][50 * w + 30], 255)

    def test_refuse_and_size(self):
        with self.assertRaises(S.SelectError):
            S.refuse_real_model("https://example.com/sam.onnx")
        with self.assertRaises(S.SelectError):
            S.refuse_real_model("/tmp/model.onnx")
        os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
        S.refuse_real_model(None)  # 何もなければ通る
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(S.SelectError):
                S.refuse_real_model(None)
        finally:
            del os.environ["GPM_AI_ALLOW_REAL_CALLS"]
        with self.assertRaises(S.SelectError):
            S.check_size(5000, 5000)

    def test_local_and_png(self):
        import tempfile
        with self.assertRaises(S.SelectError):
            S.check_local_file("https://example.com/sky.png")
        with tempfile.TemporaryDirectory() as d:
            real = Path(d) / "sky.png"
            real.write_bytes(S.mask_png(b"\xff\x00\xff\x00", 2, 2))
            self.assertEqual(S.check_local_file(real), real)
            link = Path(d) / "link.png"
            link.symlink_to(real)
            with self.assertRaises(S.SelectError):
                S.check_local_file(link)
            self.assertTrue(real.read_bytes().startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
