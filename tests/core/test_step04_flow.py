# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-46〜4-50 の単体テスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import dbbanner, idphoto, pngio, provcheck, sheetjob, syncbox  # noqa: E402


class TestStep04Flow(unittest.TestCase):
    def test_idphoto_fit_crop_and_refuse(self):
        box = idphoto.fit_aspect_box(120, 90, 20, 10, 80, 70, "30x40")
        self.assertEqual(box, (34, 10, 52, 70))  # 70 * 3 // 4 = 52
        raw = bytes([10, 20, 30, 255] * (120 * 90))
        cropped = idphoto.crop_rgba(raw, 120, 90, box)
        self.assertEqual(len(cropped), 52 * 70 * 4)
        self.assertEqual(idphoto.naive_stretch(120, 90, 3, 4)[:2], (60, 80))
        with self.assertRaises(idphoto.IdPhotoError):
            idphoto.fit_aspect_box(120, 90, 100, 10, 40, 40, "30x40")
        with self.assertRaises(idphoto.IdPhotoError):
            idphoto.refuse_face_model()
        old = os.environ.get("GPM_AI_ALLOW_REAL_CALLS")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception):
                idphoto.refuse_face_model()
        finally:
            if old is None:
                os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
            else:
                os.environ["GPM_AI_ALLOW_REAL_CALLS"] = old

    def test_provcheck_scan_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            plain = pngio.write(4, 4, 4, [bytes([100, 100, 100, 255] * 4) for _ in range(4)])
            (p / "plain.png").write_bytes(plain)
            marked = plain.replace(b"IEND", b"caBX", 1)
            marked = marked + b"trainedAlgorithmicMedia"
            (p / "marked.png").write_bytes(marked)
            # symlink should be skipped
            os.symlink(p / "plain.png", p / "link.png")
            rows = provcheck.scan_folder(p)
            self.assertEqual(len(rows), 2)
            by_name = {r["file"]: r for r in rows}
            self.assertEqual(by_name["plain.png"]["boxes"], "なし")
            self.assertIn("来歴なし＝人が撮った、ではない", by_name["plain.png"]["limit"])
            self.assertIn("trainedAlgorithmicMedia", by_name["marked.png"]["hints"])
            self.assertEqual(provcheck.naive_judge(False), "来歴なし（生成AIではない）")
            old = os.environ.get("GPM_AI_ALLOW_REAL_CALLS")
            os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
            try:
                with self.assertRaises(Exception):
                    provcheck.refuse_detector()
            finally:
                if old is None:
                    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
                else:
                    os.environ["GPM_AI_ALLOW_REAL_CALLS"] = old

    def test_sheetjob_csv_and_formula_safety(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            csv_p = p / "sheet.csv"
            csv_p.write_text("title,color\n見出しA,#2060A0\n=EVIL,#C03030\n", encoding="utf-8")
            items = sheetjob.load_rows(csv_p)
            self.assertEqual(len(items), 2)
            self.assertEqual(items[0]["color"], "#2060A0")
            out_rows = sheetjob.result_csv_rows(items)
            self.assertTrue(out_rows[2][1].startswith("'="))
            self.assertEqual(sheetjob.naive_write_back(csv_p), csv_p)
            with self.assertRaises(sheetjob.SheetJobError):
                sheetjob.refuse_sheets_api()

    def test_dbbanner_strictjson_and_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            js = p / "articles.json"
            js.write_text('{"items":[{"title":"記事1","tag":"案内"},{"title":"記事2","tag":"手順"}]}',
                          encoding="utf-8")
            items = dbbanner.load_items(js)
            self.assertEqual(len(items), 2)
            self.assertEqual(items[0]["file"], "01_案内_記事1.png")
            bad = p / "bad.json"
            bad.write_text('{"items":[{"title":"A","title":"B"}]}', encoding="utf-8")
            with self.assertRaises(dbbanner.DbBannerError):
                dbbanner.load_items(bad)
            with self.assertRaises(dbbanner.DbBannerError):
                dbbanner.refuse_notion_api()

    def test_syncbox_no_overwrite_and_symlink_reject(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            real = p / "sync"
            real.mkdir()
            p1 = syncbox.plan_export_path(real, "photo")
            self.assertEqual(p1.name, "photo.png")
            p1.write_bytes(b"PNG")
            p2 = syncbox.plan_export_path(real, "photo")
            self.assertEqual(p2.name, "photo (2).png")
            self.assertEqual(syncbox.naive_overwrite_name(real, "photo.png"), p1)
            link_dir = p / "linkdir"
            os.symlink(real, link_dir)
            with self.assertRaises(syncbox.SyncBoxError):
                syncbox.plan_export_path(link_dir, "photo")
            with self.assertRaises(syncbox.SyncBoxError):
                syncbox.refuse_cloud_api()


if __name__ == "__main__":
    unittest.main()
