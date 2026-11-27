# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-62 Excel 台帳と画像の突き合わせの部品のテスト（GIMP なしで動く）。AI は使わない
import csv
import io
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
from gpm_core import ledger as L  # noqa: E402
from make_ledger_fixtures import IMAGES, LEDGER, bomb_bytes, xlsx_bytes  # noqa: E402


class TestLedger(unittest.TestCase):
    def test_xlsx_and_match(self):
        rows = L.read_xlsx(xlsx_bytes(LEDGER))
        self.assertEqual([c.text for c in rows[0]], ["商品コード", "商品名", "価格"])
        self.assertEqual(rows[3][0], L.Cell("123", True))
        codes, bad = L.codes_from(rows, "商品コード")
        res = L.match(codes, IMAGES, bad=bad)
        self.assertEqual([c.shown for c in res.missing], ["123", "CD-200"])
        self.assertEqual(res.extra, ["00123.jpg", "=1+2.png", "XY-999.jpg"])
        self.assertEqual([(c.shown, c.row) for c in res.dup], [("AB-100", 7)])
        self.assertEqual([(c.shown, f) for c, f in res.hints], [("123", "00123.jpg")])
        self.assertEqual(res.files["AB-123"], ["ab-123.png", "AB-123_2.png"])

    def test_naive_failures(self):
        naive = L.read_xlsx(xlsx_bytes(LEDGER), naive_numbers=True)
        self.assertEqual(naive[4][0].text, "4567.0")                         # 数値のまま文字にすると .0 がつく
        codes, _ = L.codes_from(naive, "商品コード", key=L.naive_key)
        res = L.match(codes, IMAGES, key=L.naive_key, suffix=False)
        self.assertIn("ＡＢ－１２３ ", [c.shown for c in res.missing])      # 全角と空白のまま
        self.assertIn("4567.0", [c.shown for c in res.missing])
        self.assertIn("AB-123_2.png", res.extra)                            # 2 枚目が余りになる
        self.assertEqual(L.norm("ＡＢ－１２３ "), "AB-123")
        self.assertEqual(L.norm("ｶﾞ"), "ガ")
        self.assertEqual(L.norm("\u30ab\u3099"), "\u30ac")  # macOS のファイル名のように濁点が分かれた形
        self.assertEqual(L.image_key("ab-123_12.png"), "AB-123")
        self.assertEqual(L.image_key("ab-123_123.png"), "AB-123_123")       # 3 けたは別のコード

    def test_csv_ledger_and_report(self):
        buf = io.StringIO(newline="")
        w = csv.writer(buf)
        for r in LEDGER:
            w.writerow(r)
        rows = L.read_csv(("\ufeff" + buf.getvalue()).encode("utf-8"))
        codes, bad = L.codes_from(rows, "商品コード")
        res = L.match(codes, IMAGES, bad=bad)
        self.assertEqual([c.shown for c in res.missing], ["123", "CD-200"])  # CSV の 123 は文字なので、0 のヒントは出ない
        self.assertEqual(res.hints, [])
        with self.assertRaises(L.LedgerError):
            L.read_csv("商品コード\nA\n".encode("cp932"))
        rows = L.report_rows(L.match(*L.codes_from(L.read_xlsx(xlsx_bytes(LEDGER)), "商品コード")[:1], IMAGES), {"x.jpg": "小さい"})
        txt = L.report_csv(rows)
        self.assertTrue(txt.startswith("\ufeff種類,商品コード"))
        self.assertIn("'=1+2.png", txt)                                     # 式として動かない
        self.assertNotIn(",=1+2.png", txt)
        self.assertEqual([L.cell_safe(x) for x in ("=A1", "+1", "-1", "@x", "AB", "")], ["'=A1", "'+1", "'-1", "'@x", "AB", ""])
        self.assertEqual([L.cell_safe(x) for x in ("\uff1dA1", "\uff0b1", "\uff20x", "\tx")], ["'\uff1dA1", "'\uff0b1", "'\uff20x", "'\tx"])
        # 頭に空白があって、そのあとに = が来る値にもつける。値そのもの（空白）は残す
        self.assertEqual([L.cell_safe(x) for x in (" =1+2", "\u3000=1+2", "  @x", " AB")], ["' =1+2", "'\u3000=1+2", "'  @x", " AB"])

    def test_utf16_entity(self):
        """UTF-16・UTF-32 の XML の実体（XXE の入口）。UTF-8 のバイト列を探すだけでは見つからない。"""
        xml = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a [<!ENTITY x "' + "A" * 1000 + '">]><a>&x;</a>'
        raw = xml.encode("utf-16")
        self.assertNotIn(b"<!DOCTYPE", raw.upper())                         # 古い検査はすり抜ける
        try:
            self.assertEqual(len(ET.fromstring(raw).text), 1000)            # Expat は UTF-16 の実体を展開する
        except ET.ParseError:
            pass                                                             # 展開を断る Expat なら、それでよい
        for enc in ("utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"):
            with self.subTest(enc=enc):
                with self.assertRaises(L.LedgerError) as cm:
                    L.utf8_xml_text(xml.replace("UTF-16", enc.upper()).encode(enc))
                self.assertIn("UTF-8", str(cm.exception))
                with self.assertRaises(L.LedgerError):
                    L.read_xlsx(xlsx_bytes(LEDGER, doctype=True, encoding=enc))
                with self.assertRaises(L.LedgerError):                      # DOCTYPE がなくても、UTF-8 でなければ読まない
                    L.read_xlsx(xlsx_bytes(LEDGER, encoding=enc))
        with self.assertRaises(L.LedgerError) as cm:
            L.utf8_xml_text(b'<?xml version="1.0" encoding="ISO-8859-1"?><a/>')
        self.assertIn("ISO-8859-1", str(cm.exception))
        self.assertEqual(L.utf8_xml_text(b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?><a/>')[:5], "<?xml")

    def test_entries_and_limits(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for i in range(L.MAX_ENTRIES + 1):
                z.writestr(f"x/{i}.xml", b"<a/>")
        with self.assertRaises(L.LedgerError) as cm:
            L.read_xlsx(buf.getvalue())
        self.assertIn("部品が多すぎ", str(cm.exception))
        wide = [["商品コード"] + [f"列{i}" for i in range(L.MAX_COLS + 5)], ["AB-1"] + ["x"] * (L.MAX_COLS + 5)]
        rows = L.read_xlsx(xlsx_bytes(wide))                                 # 201 列目から先は読まない（ファイルは断らない）
        self.assertEqual(len(rows[0]), L.MAX_COLS)

    def test_refusals(self):
        for data, word in ((xlsx_bytes(LEDGER, doctype=True), "DOCTYPE"), (bomb_bytes(), "圧縮率"),
                           (b"PK\x03\x04broken", "ZIP"), (b"not a zip", "ZIP"),
                           (b"0" * (L.MAX_LEDGER_BYTES + 1), "大きすぎ")):
            with self.assertRaises(L.LedgerError) as cm:
                L.read_xlsx(data)
            self.assertIn(word, str(cm.exception))
        rows = L.read_xlsx(xlsx_bytes(LEDGER))
        with self.assertRaises(L.LedgerError) as cm:
            L.codes_from(rows, "品番")
        self.assertIn("商品コード・商品名・価格", str(cm.exception))
        codes, bad = L.codes_from(L.read_xlsx(xlsx_bytes([["商品コード"], ["A/B"], ["A\u202eB"], ["X" * 65], ["OK"]])), "商品コード")
        self.assertEqual([c.shown for c in codes], ["OK"])
        self.assertEqual([n for n, _ in bad], [2, 3, 4])
        self.assertEqual(L.check_size(400, 300, 800), "小さい（400×300。短い辺が 800 画素より小さい）")
        self.assertIsNone(L.check_size(400, 300, 0))
        with tempfile.TemporaryDirectory() as d:
            for n in ("a.jpg", ".hidden.jpg", "b.txt", "c.PNG"):
                (Path(d) / n).write_bytes(b"x")
            (Path(d) / "sub").mkdir()
            (Path(d) / "link.jpg").symlink_to(Path(d) / "a.jpg")
            self.assertEqual(L.list_images(d), ["a.jpg", "c.PNG"])
            p = Path(d) / "x.txt"
            p.write_text("a")
            with self.assertRaises(L.LedgerError):
                L.read_ledger(p)

    def test_declaration_not_at_start(self):
        # _ENC は先頭の宣言だけを見る。途中の宣言は XML として誤りなので、Expat が断る（読まずに止まる）ことを確かめる
        for body in ('<?xml version="1.0"?><a><?xml version="1.0" encoding="UTF-16"?></a>',
                     '<a/>\n<?xml version="1.0" encoding="UTF-16"?>'):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("x.xml", body.encode("utf-8"))
            with zipfile.ZipFile(buf) as z, self.assertRaises(L.LedgerError):
                L._xml(z, "x.xml")


if __name__ == "__main__":
    unittest.main()
