# SPDX-License-Identifier: MIT
"""ステップ4-11〜4-15 の手元計算（顔のモデル・深さのモデル・OpenCV は使わない）。"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import localwarp as W  # noqa: E402
from gpm_core import depthuse as D  # noqa: E402
from gpm_core import harmonize as H  # noqa: E402
from gpm_core import panoblend as P  # noqa: E402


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


def px(data, w, x, y):
    i = (y * w + x) * 4
    return list(data[i:i + 4])


class TestLocalWarp(unittest.TestCase):
    def test_move_and_refusals(self):
        w, h = 40, 30
        data = solid(w, h, (180, 180, 180))
        data = blit(data, w, h, 18, 12, 4, 4, (255, 255, 255))  # 明るい点（失敗の中心）
        data = blit(data, w, h, 8, 14, 4, 4, (20, 20, 20))      # 暗い点（正しい中心）
        bx, by = W.naive_brightest(data, w, h)
        self.assertTrue(18 <= bx < 22 and 12 <= by < 16, (bx, by))
        moved_wrong = W.local_move(data, w, h, bx, by, 8, 0, 10)
        moved = W.local_move(data, w, h, 10, 16, 8, 0, 10)
        # 正しい中心の右へ、暗い色が移る。明るい点はほぼその場
        self.assertLess(px(moved, w, 18, 16)[0], 80)
        self.assertGreater(px(moved_wrong, w, 18, 16)[0], 150)
        with self.assertRaises(W.WarpPtsError):
            W.local_move(data, w, h, 10, 16, 0, 0, 6)
        with self.assertRaises(Exception):
            W.refuse_real_model("https://example.com/face.onnx")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception) as e:
                W.refuse_real_model(None)
            self.assertIn("GPM_AI_ALLOW_REAL_CALLS", str(e.exception))
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)


class TestDepthUse(unittest.TestCase):
    def test_light_and_blur(self):
        w, h = 40, 30
        data = solid(w, h, (160, 160, 160))
        height = D.bump_height(w, h, 20, 15, 12)
        left = D.shade(data, w, h, height, azimuth=180, elevation=30)
        right = D.shade(data, w, h, height, azimuth=0, elevation=30)
        # 左から光を当てると、小山の左が右より明るい
        self.assertGreater(px(left, w, 14, 15)[0], px(left, w, 26, 15)[0])
        self.assertGreater(px(right, w, 26, 15)[0], px(right, w, 14, 15)[0])
        flat = D.naive_flat_light(data, w, h, 40)
        self.assertEqual(px(flat, w, 2, 2)[0], px(flat, w, 30, 20)[0])
        depth = D.linear_height(w, h, 0, 0, w - 1, 0)
        sharp = D.blur_by_depth(data, w, h, depth, 0, 4)
        # 左はシャープ（元に近い）、右はぼけるので端の値は地のまま測りにくい。
        # 代わりに、縦の細い線を右に置いて、ぼかしで周囲に色がにじむことを見る
        lined = blit(data, w, h, 32, 5, 2, 20, (20, 20, 200))
        out = D.blur_by_depth(lined, w, h, depth, 0, 4)
        uni = D.uniform_blur(lined, w, h, 4)
        # 左の地は、可変ぼかしでは線の青がほとんど来ない。全面ぼかしではにじむ
        self.assertLess(abs(px(out, w, 4, 15)[2] - 160), 8)
        self.assertGreater(px(uni, w, 28, 15)[2], 160)  # 線の青が左隣にも
        with self.assertRaises(Exception):
            D.refuse_real_model("https://example.com/midas.onnx")


class TestHarmonize(unittest.TestCase):
    def test_surround_not_shadow(self):
        w, h = 40, 30
        data = solid(w, h, (40, 80, 200))  # 青い地
        data = blit(data, w, h, 12, 8, 14, 14, (200, 40, 40))  # 赤い物
        mask = bytes(255 if 12 <= x < 26 and 8 <= y < 22 else 0 for y in range(h) for x in range(w))
        self_m = H.naive_self_match(data, w, h, mask)
        # 自分自身に合わせると、赤い物の色はほぼそのまま
        self.assertGreater(px(self_m, w, 18, 14)[0], 160)
        shadowed = H.naive_shadow(data, w, h, mask, 8, 8, 40)
        # 物の右下の地に、灰色の影が乗る
        self.assertEqual(px(shadowed, w, 28, 22)[:3], [40, 40, 40])
        matched = H.match_surround(data, w, h, mask, 1.0)
        # 物の赤みは落ち、青みが上がる。地は変わらない
        self.assertLess(px(matched, w, 18, 14)[0], px(data, w, 18, 14)[0])
        self.assertGreater(px(matched, w, 18, 14)[2], px(data, w, 18, 14)[2])
        self.assertEqual(px(matched, w, 2, 2), px(data, w, 2, 2))
        with self.assertRaises(H.HarmonizeError):
            H.match_surround(data, w, h, bytes([255]) * (w * h))


class TestPanoBlend(unittest.TestCase):
    def test_offset_blend_and_refusals(self):
        a = solid(30, 20, (200, 40, 40))
        b = solid(30, 20, (40, 40, 200))
        stacked = P.naive_stack(a, 30, 20, b, 30, 20)
        # (0,0) に重ねると、見えるのは上の青だけ
        self.assertEqual(px(stacked, 30, 5, 5)[:3], [40, 40, 200])
        joined, cw, ch = P.place_and_blend(a, 30, 20, b, 30, 20, 20, 0)
        self.assertEqual((cw, ch), (50, 20))
        self.assertEqual(px(joined, cw, 4, 10)[:3], [200, 40, 40])   # 左は A
        self.assertEqual(px(joined, cw, 46, 10)[:3], [40, 40, 200])  # 右は B
        mid = px(joined, cw, 25, 10)  # 重なり
        self.assertTrue(80 < mid[0] < 180 and 80 < mid[2] < 180)
        with self.assertRaises(P.PanoBlendError):
            P.check_shift(0, 0)
        with self.assertRaises(P.PanoBlendError):
            P.refuse_stitcher()
        with self.assertRaises(Exception):
            P.refuse_real_model("https://example.com/stitch.onnx")


if __name__ == "__main__":
    unittest.main()
