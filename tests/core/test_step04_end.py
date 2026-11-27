# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-56〜4-58（redactbox / assetcheck / diffspec）の単体テスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import assetcheck, diffspec, pngio, redactbox  # noqa: E402


class TestStep04End(unittest.TestCase):
    def test_redactbox_fill_and_refuse(self):
        w, h = 20, 20
        src = bytes([100, 150, 200, 255] * (w * h))
        out = redactbox.fill_box_rgba(src, w, h, 4, 4, 8, 8)
        self.assertEqual(src[:4], bytes((100, 150, 200, 255)))
        i = (6 * w + 6) * 4
        self.assertEqual(out[i:i + 4], bytes((16, 16, 20, 255)))
        self.assertEqual(out[:4], bytes((100, 150, 200, 255)))
        with self.assertRaises(redactbox.RedactBoxError):
            redactbox.fill_box_rgba(src, w, h, 16, 4, 8, 8)
        with self.assertRaises(redactbox.RedactBoxError):
            redactbox.refuse_ocr()
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                redactbox.refuse_real_model(None)
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)

    def test_assetcheck_scan_and_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            raw_small = pngio.write(20, 20, 4, [bytes([10, 20, 30, 128] * 20) for _ in range(20)])
            (p / "small_ok.png").write_bytes(raw_small)
            link_f = p / "link.png"
            link_f.symlink_to(p / "small_ok.png")
            items = assetcheck.scan_assets(p, min_edge=400)
            self.assertEqual(len(items), 1)
            self.assertIn("小さい", items[0]["res_note"])
            self.assertIn("半透明画素あり", items[0]["alpha_note"])
            rows = assetcheck.rows_for_csv(items)
            self.assertEqual(len(rows), 2)
        with self.assertRaises(assetcheck.AssetCheckError):
            assetcheck.refuse_reverse_search()
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                assetcheck.refuse_real_model(None)
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)

    def test_diffspec_compare_and_refuse(self):
        w, h = 10, 10
        a = bytearray([50, 50, 50, 255] * (w * h))
        b = bytearray(a)
        b[0:4] = bytes((200, 50, 50, 255))
        info, diff_buf = diffspec.compare_rgba(bytes(a), bytes(b), w, h, tol=2)
        self.assertEqual(info["diff_pixels"], 1)
        self.assertEqual(info["max_delta"], 150)
        self.assertFalse(info["passed"])
        self.assertEqual(diff_buf[0:4], bytes((220, 45, 45, 255)))
        txt = diffspec.build_plan_text("sample", info)
        self.assertIn("test_sample.py", txt)
        with self.assertRaises(diffspec.DiffSpecError):
            diffspec.refuse_recursive_gimp()
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                diffspec.refuse_real_model(None)
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)


if __name__ == "__main__":
    unittest.main()
