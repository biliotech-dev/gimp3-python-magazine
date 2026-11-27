# SPDX-License-Identifier: MIT
"""ステップ4-21〜4-25 の手元計算（真正性の証明・文章のモデル・ネットの素材は使わない）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import c2pread as C2  # noqa: E402
from gpm_core import shortcmd as SC  # noqa: E402
from gpm_core import rateflag as RF  # noqa: E402
from gpm_core import sizerule as SR  # noqa: E402
from gpm_core import iconpick as IP  # noqa: E402
from gpm_core import pngio  # noqa: E402


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


class TestC2pRead(unittest.TestCase):
    def test_sample_not_proof(self):
        data = C2.sample_bytes()
        doc = C2.parse_bytes(data)
        self.assertTrue(doc["found"])
        self.assertTrue(any(c["kind"] == "caBX" for c in doc["chunks"]))
        self.assertEqual(C2.naive_trust(True), "正しい出自です")
        lines = C2.describe(doc)
        self.assertTrue(any("証明しません" in l for l in lines))
        self.assertIn(C2.NOTE, lines)
        with self.assertRaises(C2.C2pError):
            C2.refuse_sign()
        with self.assertRaises(C2.C2pError):
            C2.refuse_lib()
        with self.assertRaises(C2.C2pError):
            C2.check_local_file("https://example.com/c2pa.png")
        plain = pngio.write(1, 1, 4, [bytes((10, 10, 10, 255))])
        self.assertFalse(C2.parse_bytes(plain)["found"])


class TestShortCmd(unittest.TestCase):
    def test_allowlist_and_flip(self):
        self.assertEqual(SC.parse_cmd("  左右反転  "), "flip-h")
        with self.assertRaises(SC.ShortCmdError):
            SC.parse_cmd("ぼかしてきれいにして")
        w, h = 4, 2
        # left red, right blue
        row = bytes((200, 0, 0, 255, 200, 0, 0, 255, 0, 0, 200, 255, 0, 0, 200, 255))
        data = row * 2
        out = SC.apply_cmd(data, w, h, "flip-h")
        self.assertEqual(list(out[0:4]), [0, 0, 200, 255])
        gray = SC.apply_cmd(data, w, h, "gray")
        self.assertEqual(gray[0], gray[1])
        executed, queued = [], []
        SC.naive_eval("print(1)", executed)
        SC.naive_would_send("きれいにして", queued)
        self.assertEqual(executed, ["eval"])
        self.assertEqual(queued, ["きれいにして"])
        with self.assertRaises(SC.ShortCmdError):
            SC.refuse_api()


class TestRateFlag(unittest.TestCase):
    def test_csv_not_image(self):
        rows = RF.upsert([], "a.png", 3, "赤", "採用")
        rows = RF.upsert(rows, "b.png", 0, "なし", "なし")
        text = RF.table(rows)
        back = RF.parse_rows(text)
        self.assertEqual(len(back), 2)
        self.assertEqual(back[0]["file"], "a.png")
        self.assertEqual(back[0]["star"], "3")
        touched = []
        RF.naive_write_image("/tmp/secret.jpg", touched)
        self.assertIn("/tmp/secret.jpg", touched)
        with self.assertRaises(RF.RateFlagError):
            RF.check_name("../secret.jpg")
        with self.assertRaises(RF.RateFlagError):
            RF.refuse_catalog()


class TestSizeRule(unittest.TestCase):
    def test_fit_not_stretch(self):
        # 40x20 into 20x20, center -> 20x10 at (0,5)
        self.assertEqual(SR.box(40, 20, 20, 20, "中央"), (0, 5, 20, 10))
        data = solid(4, 2, (200, 40, 40))
        stretched = SR.naive_stretch(data, 4, 2, 2, 2)
        fitted = SR.place(data, 4, 2, 2, 2, "center")
        # stretch fills all 4 pixels; fit has transparent top/bottom or sides
        self.assertEqual(len(stretched), 2 * 2 * 4)
        trans = sum(1 for i in range(0, len(fitted), 4) if fitted[i + 3] == 0)
        self.assertGreater(trans, 0)
        with self.assertRaises(SR.SizeRuleError):
            SR.refuse_generate()


class TestIconPick(unittest.TestCase):
    def test_local_name_not_url(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "arrow-left.png").write_bytes(pngio.write(2, 2, 4, [bytes((10, 20, 30, 255) * 2)] * 2))
            (d / "arrow-left.license").write_text("CC0 見本\n", encoding="utf-8")
            (d / "other.png").write_bytes(pngio.write(2, 2, 4, [bytes((1, 2, 3, 255) * 2)] * 2))
            hits = IP.find_icons(d, "arrow")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["name"], "arrow-left.png")
            self.assertIn("CC0", hits[0]["license"])
            queued = []
            IP.naive_would_fetch("https://example.com/icon.png", queued)
            self.assertEqual(queued, ["https://example.com/icon.png"])
            with self.assertRaises(IP.IconPickError):
                IP.check_query("https://example.com/x")
            with self.assertRaises(IP.IconPickError):
                IP.refuse_net()


if __name__ == "__main__":
    unittest.main()
