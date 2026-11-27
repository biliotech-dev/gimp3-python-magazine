# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-7 の共通部品（gpm_core.qr）のテスト（GIMP なしで動く）。

模様の正しさは、公開されているライブラリ qrcode（BSD）で作った模様のハッシュと比べる。
ハッシュは 2026-11-16 に、/tmp の使い捨ての仮想環境に入れた qrcode 8.x で作った（リポジトリには入れない）。
"""
import hashlib
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))

from gpm_core import qr  # noqa: E402

REFERENCE = [  # (文字, レベル, 型番, マスク, qrcode で作った模様の sha256 の先頭 16 文字)
    ("HELLO", "L", 1, 3, "7a381bcb34d02f3a"),
    ("https://example.com/", "M", 2, 4, "b5ccec139e888019"),
    ("こんにちは、QR", "H", 3, 2, "d7ac046515350bde"),
    ("a" * 100, "Q", 8, 0, "f5e6f554d1e3c6a9"),
    ("https://biliotech.example/kindle?id=12345&ref=gimp", "H", 6, 5, "19ec4a6dae1ee4d0"),
    ("x" * 270, "L", 10, 7, "41cc0dea27995c1e"),
]


def digest(mods):
    s = "".join("".join("1" if c else "0" for c in row) for row in mods)
    return hashlib.sha256(s.encode()).hexdigest()[:16]


class TestEncode(unittest.TestCase):
    def test_same_as_reference_library(self):
        for text, level, version, mask, h in REFERENCE:
            q = qr.encode(text, level, mask=mask)
            self.assertEqual((q.version, q.size), (version, 17 + 4 * version))
            self.assertEqual(digest(q.modules), h, (text[:10], level))

    def test_auto_mask_is_lowest_penalty(self):
        q = qr.encode("https://example.com/", "M")
        scores = [qr.penalty(qr.encode("https://example.com/", "M", mask=k).modules) for k in range(8)]
        self.assertEqual(scores[q.mask], min(scores))

    def test_capacity(self):
        self.assertEqual(qr.byte_capacity(1, "L"), 17)
        self.assertEqual(qr.byte_capacity(1, "H"), 7)
        self.assertEqual(qr.byte_capacity(10, "L"), 271)
        self.assertEqual(qr.byte_capacity(10, "H"), 119)
        self.assertEqual(qr.encode("x" * 17, "L").version, 1)
        self.assertEqual(qr.encode("x" * 18, "L").version, 2)
        with self.assertRaises(qr.QRError):
            qr.encode("x" * 120, "H")

    def test_rs(self):
        # 型番 1-M「01234567」（数字モード）のデータ部分の誤り訂正。qrcode（BSD）の計算と同じ値（2026-11-16 に確認）
        data = [0x10, 0x20, 0x0C, 0x56, 0x61, 0x80, 0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11, 0xEC, 0x11]
        self.assertEqual(qr.rs_remainder(data, 10), [0xA5, 0x24, 0xD4, 0xC1, 0xED, 0x36, 0xC7, 0x87, 0x2C, 0x55])

    def test_bad_text(self):
        for bad in ["", "abc\u202edef", "javascript:alert(1)", " JavaScript:x", "data:text/html,x", "a\x00b"]:
            with self.assertRaises(qr.QRError, msg=repr(bad)):
                qr.encode(bad)
        with self.assertRaises(qr.QRError):
            qr.encode("abc", "X")


class TestDrawing(unittest.TestCase):
    def test_colors(self):
        self.assertAlmostEqual(qr.check_colors("#000000", "#FFFFFF"), 21.0)
        with self.assertRaises(qr.QRError):
            qr.check_colors("#FFFFFF", "#000000")      # 明暗が逆
        with self.assertRaises(qr.QRError):
            qr.check_colors("#888888", "#FFFFFF")      # 差が小さい（3.5）
        with self.assertRaises(qr.QRError):
            qr.check_colors("black", "#FFFFFF")

    def test_bytes_and_quiet_zone(self):
        q = qr.encode("HELLO", "L")
        b = qr.rgba_bytes(q, 2, "#102030", "#FFFFFF")
        side = qr.side_px(q, 2)
        self.assertEqual(side, (21 + 8) * 2)
        self.assertEqual(len(b), side * side * 4)
        px = lambda x, y: b[(y * side + x) * 4:(y * side + x) * 4 + 4]
        self.assertEqual(px(7, 7), b"\xff\xff\xff\xff")          # 余白
        self.assertEqual(px(8, 8), b"\x10\x20\x30\xff")          # 位置検出パターンの角

    def test_logo_box(self):
        q = qr.encode("https://example.com/", "H")              # 型番 3（29x29）
        self.assertEqual(q.version, 3)
        self.assertEqual(qr.logo_box(q, 20), (10, 9))
        for bad in (4, 26, True, 20.0):
            with self.assertRaises(qr.QRError):
                qr.logo_box(q, bad)

    def test_module_px(self):
        for bad in (0, 41, True, 8.0):
            with self.assertRaises(qr.QRError):
                qr.check_module_px(bad)


if __name__ == "__main__":
    unittest.main()
