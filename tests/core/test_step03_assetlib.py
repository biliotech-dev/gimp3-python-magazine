# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import assetlib as A  # noqa: E402


def tiny_png(path, w=2, h=1, color=b"\xff\x00\x00"):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\x00" + color * w for _ in range(h))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class TestAssetLib(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(os.path.realpath(self.tmp.name))     # macOS の一時フォルダ（/var→/private/var）でも同じ場所になる
        self.lib = self.d / "lib"
        self.lib.mkdir()
        self.src = self.d / "src.png"
        tiny_png(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_and_list(self):
        a = A.write_item(self.lib, self.src, " ロゴ ", ["赤", "見出し"], "20261118-120000-0000abcd")
        b = A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-0000abce")    # 同じ名前でも別の ID
        self.assertEqual(sorted(p.name for p in self.lib.iterdir()),
                         ["20261118-120000-0000abcd.json", "20261118-120000-0000abcd.png",
                          "20261118-120000-0000abce.json", "20261118-120000-0000abce.png"])
        items, skipped = A.list_items(self.lib)
        self.assertEqual([(i.name, i.tags, i.width) for i in items], [("ロゴ", ["赤", "見出し"], 2), ("ロゴ", [], 2)])
        self.assertEqual(skipped, [])
        self.assertEqual(A.check_png(self.lib, a), (self.lib / a.png).read_bytes())     # 確かめたバイトを返す
        with self.assertRaises(FileExistsError):                                      # 上書きしない
            A.write_item(self.lib, self.src, "x", [], a.id)
        self.assertNotIn('"src', (self.lib / (b.id + ".json")).read_text(encoding="utf-8"))   # 元の場所は書かない
        self.assertTrue(A.ID_RE.fullmatch(A.new_id()))

    def test_find(self):
        A.write_item(self.lib, self.src, "ロゴ", ["赤"], "20261118-120000-00000001")
        A.write_item(self.lib, self.src, "ロゴ 白", ["白"], "20261118-120000-00000002")
        items, _ = A.list_items(self.lib)
        self.assertEqual([i.name for i in A.find(items, "ロゴ")], ["ロゴ"])            # ぴったりが優先
        self.assertEqual([i.name for i in A.find(items, "白")], ["ロゴ 白"])
        self.assertEqual(A.find(items, ""), [])

    def test_same_name_pick_by_id(self):
        A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-0000aaaa")
        A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-0000bbbb")
        items, _ = A.list_items(self.lib)
        hits = A.find(items, "ロゴ")
        self.assertEqual(len(hits), 2)
        self.assertIn("同じ名前「ロゴ」の素材が 2 個", A.pick_error(hits))
        self.assertIn("ID（後ろの 8 けた）", A.pick_error(hits))
        self.assertEqual([i.id for i in A.find(items, "0000bbbb")], ["20261118-120000-0000bbbb"])
        self.assertEqual([i.id for i in A.find(items, "20261118-120000-0000aaaa")], ["20261118-120000-0000aaaa"])
        self.assertEqual(A.find(items, "0000cccc"), [])
        self.assertIn("ありません", A.pick_error([]))

    def test_unreadable_json_is_skipped_and_listing_continues(self):
        from unittest import mock
        a = A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-00000001")
        A.write_item(self.lib, self.src, "帯", [], "20261118-120000-00000002")
        real = os.open

        def fake(path, *args, **kw):
            if Path(path).name == a.id + ".json":
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        with mock.patch.object(os, "open", fake):
            items, skipped = A.list_items(self.lib)
        self.assertEqual([i.name for i in items], ["帯"])
        self.assertEqual(skipped, [f"{a.id}.json：読めません（PermissionError）"])

    def test_json_swapped_after_check_is_not_followed_nor_read_whole(self):
        from unittest import mock
        a = A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-00000001")
        b = A.write_item(self.lib, self.src, "帯", [], "20261118-120000-00000002")
        big = self.d / "big.json"
        big.write_bytes(b" " * (A.MAX_JSON * 64))
        secret = self.d / "secret.json"
        secret.write_text((self.lib / (b.id + ".json")).read_text(encoding="utf-8"), encoding="utf-8")
        (self.lib / (a.id + ".json")).unlink()
        os.symlink(secret, self.lib / (a.id + ".json"))           # 調べたあとでリンクに入れかわった形
        js_b = self.lib / (b.id + ".json")
        js_b.unlink()
        os.link(big, js_b)                                         # 調べたあとで大きいファイルに入れかわった形
        small = os.stat_result((0o100644, 0, 0, 1, 0, 0, 10, 0, 0, 0))
        r_link, r_file, r_stat = Path.is_symlink, Path.is_file, Path.stat
        js = lambda p: p.suffix == ".json"                         # noqa: E731
        with mock.patch.object(Path, "is_symlink", lambda p: False if js(p) else r_link(p)), \
                mock.patch.object(Path, "is_file", lambda p: True if js(p) else r_file(p)), \
                mock.patch.object(Path, "stat", lambda p, **kw: small if js(p) else r_stat(p, **kw)):   # 前の確かめはだまされた、とする
            items, skipped = A.list_items(self.lib)
        self.assertEqual(items, [])
        self.assertEqual(skipped, [f"{a.id}.json：リンクか、ふつうのファイルではありません",
                                   f"{b.id}.json：16KB を超えています"])

    def test_png_bytes_are_read_once(self):
        a = A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-00000001")
        data = A.check_png(self.lib, a)
        tiny_png(self.lib / a.png, color=b"\x00\x00\xff")          # 確かめたあとで入れかわっても
        self.assertEqual(data, self.src.read_bytes())                # 手元のバイトは確かめたもの
        (self.lib / a.png).unlink()
        with self.assertRaises(A.LibraryError) as cm:
            A.check_png(self.lib, a)
        self.assertIn("同期の途中かもしれません", str(cm.exception))

    def test_untrusted_json_and_png(self):
        a = A.write_item(self.lib, self.src, "ロゴ", [], "20261118-120000-00000001")
        bad = {
            "20261118-120000-00000002.json": '{"version":1,"name":"x","tags":[],"width":2,"height":1,"sha256":"%s","file":"../secret.png"}' % a.sha256,
            "20261118-120000-00000003.json": '{"version":1,"name":"x","name":"y","tags":[],"width":2,"height":1,"sha256":"%s"}' % a.sha256,
            "20261118-120000-00000004.json": '{"version":1,"name":"x","tags":[],"width":200000,"height":200000,"sha256":"%s"}' % a.sha256,
            "20261118-120000-00000005.json": '{"version":1,"name":"\\u3000","tags":[],"width":2,"height":1,"sha256":"%s"}' % a.sha256,
            "20261118-120000-00000006.json": "x" * (A.MAX_JSON + 1),
            "notes.json": "{}",
        }
        for n, t in bad.items():
            (self.lib / n).write_text(t, encoding="utf-8")
        os.symlink(self.lib / (a.id + ".json"), self.lib / "20261118-120000-00000007.json")
        items, skipped = A.list_items(self.lib)
        self.assertEqual([i.id for i in items], [a.id])
        self.assertEqual(len(skipped), 6)                                                # notes.json は数えない
        self.assertTrue(any("file" in s for s in skipped))
        # PNG の中身が変わった・リンク
        tiny_png(self.lib / a.png, color=b"\x00\x00\xff")
        with self.assertRaises(A.LibraryError):
            A.check_png(self.lib, a)
        (self.lib / a.png).unlink()
        os.symlink(self.src, self.lib / a.png)
        with self.assertRaises(A.LibraryError):
            A.check_png(self.lib, a)

    def test_names_tags_and_folders(self):
        self.assertEqual(A.parse_tags("赤, 青、赤,, "), ["赤", "青"])
        for bad in ("a" * 21, ",".join(str(i) for i in range(11))):
            with self.assertRaises(A.LibraryError):
                A.parse_tags(bad)
        for bad in ("", "\u3000", "a" * 61):
            with self.assertRaises(A.LibraryError):
                A.clean_name(bad)
        self.assertEqual(A.clean_name("ロ\u202eゴ"), "ロゴ")
        os.symlink(self.lib, self.d / "link")              # 選んだフォルダのリンク（Mac の ~/Dropbox の形）は、本当の場所に直す
        self.assertEqual(A.check_library(self.d / "link"), Path(os.path.realpath(self.lib)))
        for bad in (self.d / "link" / "sub", self.d / "none", None, "lib"):
            with self.assertRaises(A.LibraryError):
                A.check_library(bad)
        with self.assertRaises(A.LibraryError):
            A.write_item(self.lib, self.src, "x", [], "../../x")


if __name__ == "__main__":
    unittest.main()
