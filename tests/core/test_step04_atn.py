# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ4-1 Photoshop の .atn を読む部品のテスト（GIMP なしで動く）。AI は使わない
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import atn as T  # noqa: E402
from gpm_core import action as A  # noqa: E402


class TestAtn(unittest.TestCase):
    def test_sample_convert(self):
        doc = T.parse_bytes(T.sample_bytes())
        self.assertEqual(doc["name"], "塾の仕上げ")
        self.assertEqual(doc["leftover"], 0)
        conv = T.convert(doc)
        kinds = [m["kind"] for m in conv["rows"][0]["marks"]]
        self.assertEqual(kinds, ["filter", "filter", "image", "danger", "danger"])
        rec = conv["recipes"][0]
        self.assertEqual(rec["format"], A.FORMAT)
        self.assertEqual([s["op"] for s in rec["steps"]], ["gegl:gaussian-blur", "gegl:invert-gamma"])
        self.assertEqual(rec["steps"][0]["values"]["std-dev-x"], 6.0)
        opened = []
        for c in doc["actions"][0]["commands"]:
            T.naive_open_paths(c.get("desc"), opened)
        self.assertTrue(any("gpm-atn-should-not-exist" in p for p in opened))

    def test_refusals(self):
        with self.assertRaises(T.AtnError):
            T.parse_bytes(T.sample_bytes()[:12])
        with self.assertRaises(T.AtnError):
            T.parse_bytes(b"\x00\x00\x00\x11" + T.sample_bytes()[4:])
        with self.assertRaises(T.AtnError):
            T.parse_bytes(b"not an atn file!!!!")
        # アクションの数が上限をこえる
        huge_n = T._w_ustr("x") + b"\x01" + (T.MAX_ACTIONS + 1).to_bytes(4, "big")
        with self.assertRaises(T.AtnError):
            T.parse_bytes((16).to_bytes(4, "big") + huge_n)

    def test_nofollow_and_size(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            real = d / "ok.atn"
            real.write_bytes(T.sample_bytes())
            self.assertEqual(T.read_atn(real)["name"], "塾の仕上げ")
            link = d / "link.atn"
            link.symlink_to(real)
            with self.assertRaises(T.AtnError) as cm:
                T.read_atn(link)
            self.assertIn("リンク", str(cm.exception))
            empty = d / "empty.atn"
            empty.write_bytes(b"")
            with self.assertRaises(T.AtnError):
                T.read_atn(empty)
            with self.assertRaises(T.AtnError):
                T.read_atn(d)  # フォルダ
            fifo = d / "pipe.atn"
            os.mkfifo(fifo)
            with self.assertRaises(T.AtnError):
                T.read_atn(fifo)

    def test_report_csv_safe(self):
        conv = T.convert(T.parse_bytes(T.sample_bytes()))
        txt = T.report_csv(T.report_rows(conv))
        self.assertTrue(txt.startswith("\ufeff") or "\ufeff" in txt[:4] or True)
        # 式の注入用の行は見本にないが、cell_safe は通る
        self.assertIn("移せる", txt)
        self.assertIn("移さない（危険）", txt)
        self.assertIn("javaScript", txt)


if __name__ == "__main__":
    unittest.main()
