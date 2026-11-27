# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-19 カラールックアップ（core.cubelut）の単体テスト。GIMP なしで動く。"""
import os
import sys
import tempfile
import unittest
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import cubelut as C


def px(r, g, b, a=255):
    return r | g << 8 | b << 16 | a << 24


def warm(size=17):
    lines = ['TITLE "warm"', f"LUT_3D_SIZE {size}"]
    n = size - 1
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append(f"{min(1, r / n * 1.1):.6f} {g / n:.6f} {b / n * 0.8:.6f}")
    return "\n".join(lines).encode()


class Parse(unittest.TestCase):
    def test_identity_is_identity(self):
        cube = C.parse(C.identity_text(17).encode())
        f = C.lookup_fn(cube)
        for rgb in [(0, 0, 0), (255, 255, 255), (220, 40, 40), (13, 200, 77), (128, 128, 128)]:
            self.assertEqual(f(rgb), rgb)
        self.assertEqual(C.describe(cube), "LUT 「identity」：17×17×17")

    def test_red_fastest(self):
        f = C.lookup_fn(C.parse(warm()))
        r, g, b = f((200, 100, 100))
        self.assertGreater(r, 200)
        self.assertEqual(g, 100)
        self.assertLess(b, 100)

    def test_apply_keeps_alpha_and_counts_colors(self):
        cube = C.parse(warm())
        out, n = C.apply(array("I", [px(200, 100, 100)] * 5 + [px(0, 0, 0, 0)]), cube)
        self.assertEqual(n, 2)
        self.assertEqual(out[5] >> 24, 0)
        self.assertEqual(out[0] >> 24, 255)

    def test_domain(self):
        text = C.identity_text(2).replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 0.5 0.5 0.5")
        f = C.lookup_fn(C.parse(text.encode()))
        self.assertEqual(f((64, 0, 255)), (128, 0, 255))      # 0.5 で上限に届く

    def test_bad_files(self):
        good = C.identity_text(2)
        bad = {
            "LUT_3D_SIZE がありません": "TITLE \"x\"\n",
            "より前に色の数": "0 0 0\n",
            "1D の LUT": 'LUT_1D_SIZE 4\n',
            "2〜65": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 300"),
            "足りません": "\n".join(good.splitlines()[:-1]),
            "多すぎます": good + "0 0 0\n",
            "NaN": good.replace("1.000000 1.000000 1.000000", "nan 1 1"),
            "数として読めません": good.replace("1.000000 1.000000 1.000000", "1 1 x"),
            "2 回あります": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 2\nLUT_3D_SIZE 2"),
            "知らない項目": "EVIL 1\n" + good,
            "DOMAIN_MIN は": good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 2\nDOMAIN_MIN 1 0 0\nDOMAIN_MAX 1 1 1"),
            "あとに": good + "TITLE \"x\"\n",
            "NUL": good + "\0",
            "数が長すぎます": good.replace("1.000000 1.000000 1.000000", "1." + "0" * 60 + " 1 1"),
            "\"\" で囲んで": good.replace('TITLE "identity"', "TITLE identity"),
        }
        for want, text in bad.items():
            with self.assertRaisesRegex(C.CubeError, want, msg=want):
                C.parse(text.encode() if isinstance(text, str) else text)
        last = "1.000000 1.000000 1.000000"
        strict = [                                          # 審査で「通ってしまう」と分かったもの（決まりの外）
            ("1 行が長すぎます", good.replace(last, last + " " * 300)),
            ("英数字と記号でない", good.replace('TITLE "identity"', 'TITLE "何も変えない"')),
            ("英数字と記号でない", good.replace('TITLE "identity"', 'TITLE "\u202egnp.exe"')),
            ("英数字と記号でない", good.replace(last, "\u0661 1 1")),
            ("英数字と記号でない", good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE \u0662")),
            ("CR だけの改行は使えません", good.replace("\n", "\r")),
            ("行の中に CR", good.replace(last, "1.0 1.0\r1.0")),
            ("決まりの数の書き方", good.replace(last, "0_1 1 1")),
            ("決まりの数の書き方", good.replace(last, "0x1 1 1")),
            ("決まりの数の書き方", good.replace(last, "1. 1 .")),
            ("LUT_3D_SIZE の数が読めません", good.replace("LUT_3D_SIZE 2", "LUT_3D_SIZE 1_0")),
            ("±1e\\+37", good.replace(last, "1e38 1 1")),
            ("NaN・Infinity", good.replace(last, "-Infinity 1 1")),
            ("±1e\\+37", good.replace(last, "1e999 1 1")),
            ('"" で囲んで', good.replace('TITLE "identity"', 'TITLE "a"b"')),
        ]
        for want, text in strict:
            with self.assertRaisesRegex(C.CubeError, want, msg=want):
                C.parse(text.encode() if isinstance(text, str) else text)
        with self.assertRaisesRegex(C.CubeError, "UTF-8"):
            C.parse(b"\xff\xfe" + good.encode())

    def test_clipped_values_are_counted(self):
        cube = C.parse(C.identity_text(2).replace("1.000000 1.000000 1.000000", "1.2 1 -0.1").encode())
        self.assertEqual(cube.clipped, 2)
        self.assertEqual(C.describe(cube), "LUT 「identity」：2×2×2")          # 注意は別の行
        self.assertEqual(C.clip_note(cube), "表の中の 0〜1 の外の値 2 個は、0〜1 に切って使いました")
        self.assertEqual(C.clip_note(C.parse(C.identity_text(2).encode())), "")
        self.assertEqual(C.lookup_fn(cube)((255, 255, 255)), (255, 255, 0))


class Files(unittest.TestCase):
    def test_file_limits(self):
        with tempfile.TemporaryDirectory() as d:
            fifo = Path(d) / "pipe.cube"
            os.mkfifo(fifo)
            with self.assertRaisesRegex(C.CubeError, "ふつうのファイル"):
                C.read_file(fifo)                         # 名前つきパイプで止まらない
            big = Path(d) / "big.cube"
            with open(big, "wb") as f:
                f.truncate(C.MAX_FILE_BYTES + 1)
            with self.assertRaisesRegex(C.CubeError, "大きすぎます"):
                C.read_file(big)
            ok = Path(d) / "ok.cube"
            ok.write_text(C.identity_text(3))
            self.assertEqual(C.read_file(ok).size, 3)
            crlf = Path(d) / "crlf.cube"
            crlf.write_bytes(C.identity_text(3).replace("\n", "\r\n").encode())
            self.assertEqual(C.read_file(crlf).size, 3)       # CRLF は読む（CR は外す）
            link = Path(d) / "link.cube"
            link.symlink_to(ok)
            with self.assertRaisesRegex(C.CubeError, "リンク"):
                C.read_file(link)                         # リンクは開かない（O_NOFOLLOW）
            folder = Path(d) / "dir.cube"
            folder.mkdir()
            with self.assertRaisesRegex(C.CubeError, "ふつうのファイル"):
                C.read_file(folder)
        with self.assertRaisesRegex(C.CubeError, "2,500 万"):
            C.check_pixels(6000, 5000)


if __name__ == "__main__":
    unittest.main()
