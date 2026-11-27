# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-24（処理の履歴）の記録・読み込みのテスト。GIMP なしで動く。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import history as H  # noqa: E402
from gpm_core.history import HistoryError  # noqa: E402

T = "2026-11-17T15:30:00+09:00"


def rec(seq=1, **kw):
    d = H.make_record(seq, T, "flyer.xcf", 900, 300, 300, ["背景"], "メモ", [["幅", "900"]], False)
    d.update(kw)
    return d


class Names(unittest.TestCase):
    def test_stem(self):
        self.assertEqual(H.stem_of("flyer.xcf"), "flyer")
        self.assertEqual(H.stem_of("/home/a/b/flyer.png"), "flyer")
        self.assertEqual(H.stem_of("a.b.png"), "a.b")
        self.assertEqual(H.stem_of(""), "名前なし")
        self.assertEqual(H.stem_of(".hidden"), "hidden")
        self.assertNotIn("/", H.stem_of("../../x.png"))
        self.assertEqual(H.record_name("flyer", 7), "flyer.history-0007.json")
        self.assertEqual(H.snapshot_name("flyer", 7), "flyer.history-0007.png")

    def test_time(self):
        t = H.now_text(datetime(2026, 11, 17, 6, 30, tzinfo=timezone.utc))
        self.assertTrue(H.RE_TIME.fullmatch(t))
        self.assertEqual(datetime.fromisoformat(t), datetime(2026, 11, 17, 6, 30, tzinfo=timezone.utc))
        self.assertEqual(H.now_text(datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone(timedelta(hours=9)))),
                         "2026-01-02T03:04:05+09:00")


class Settings(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(H.parse_settings("幅=450; 高さ = 150 ;"), [["幅", "450"], ["高さ", "150"]])
        self.assertEqual(H.parse_settings(""), [])
        self.assertEqual(H.parse_settings("式=1+1"), [["式", "1+1"]])      # 値はただの文字。計算しない

    def test_refuse(self):
        for s in ("幅", "幅 x=1", "=1", "幅=1;幅=2", "a\nb=1", ";".join(f"k{i}=1" for i in range(21)),
                  "k=" + "x" * 201):
            with self.assertRaises(HistoryError, msg=s):
                H.parse_settings(s)


class Validate(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(H.validate_record(rec())["seq"], 1)
        self.assertEqual(H.load_record_text(json.dumps(rec(), ensure_ascii=False))["image"], "flyer.xcf")

    def test_refuse(self):
        bad = [dict(rec(), kind="other"), dict(rec(), version=2), dict(rec(), seq=0), dict(rec(), seq=True),
               dict(rec(), time="2026-11-17 15:30"), dict(rec(), time="2026-02-30T00:00:00+09:00"),
               dict(rec(), image="../x.png"), dict(rec(), width=-1), dict(rec(), dpi=float("inf")),
               dict(rec(), layers="背景"), dict(rec(), layers=["x" * 61]), dict(rec(), note="a\nb"),
               dict(rec(), settings=[["幅", "1"], ["幅", "2"]]), dict(rec(), settings=[["a b", "1"]]),
               dict(rec(), snapshot="../secret.png"), dict(rec(), snapshot=1), dict(rec(), command="x")]
        d = rec()
        del d["note"]
        bad.append(d)
        for b in bad:
            with self.assertRaises(HistoryError, msg=repr(b)[:80]):
                H.validate_record(b)

    def test_strict_json(self):
        good = json.dumps(rec(), ensure_ascii=False)
        for t in (good[:-1] + ', "note": "x"}', good.replace("300.0", "NaN"), good.replace("300.0", "Infinity"),
                  "[1, 2]", "{", "x" * (H.MAX_RECORD_BYTES + 1)):
            with self.assertRaises(HistoryError):
                H.load_record_text(t)


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name) / "his"
        self.d.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, seq, data=None, raw=None):
        p = self.d / H.record_name("flyer", seq)
        p.write_text(raw if raw is not None else json.dumps(data or rec(seq), ensure_ascii=False), encoding="utf-8")
        return p

    def test_next_seq(self):
        self.assertEqual(H.next_seq(self.d, "flyer"), 1)
        self.write(2)
        self.write(5, raw="{broken")
        self.assertEqual(H.next_seq_naive(self.d, "flyer"), 3)
        self.assertEqual(H.next_seq(self.d, "flyer"), 6)
        (self.d / "other.history-0009.json").write_text("{}")
        (self.d / "flyer.history-12.json").write_text("{}")
        self.assertEqual(H.next_seq(self.d, "flyer"), 6)

    def test_read(self):
        self.write(1)
        self.write(2, rec(3))
        self.write(3, raw=b"\xff\xfe".decode("latin-1"))
        os.symlink(self.d / H.record_name("flyer", 1), self.d / H.record_name("flyer", 4))
        recs, problems = H.read_records(self.d, "flyer")
        self.assertEqual([r["seq"] for r in recs], [1])
        self.assertEqual(len(problems), 3)

    def test_exclusive(self):
        p = H.create_exclusive(self.d, "flyer.history-0001.json")
        H.write_record(p, rec())
        with self.assertRaises(HistoryError):
            H.create_exclusive(self.d, "flyer.history-0001.json")
        for name in ("../x.json", "sub/x.json"):
            with self.assertRaises(Exception):
                H.create_exclusive(self.d, name)
        self.assertFalse((self.d.parent / "x.json").exists())

    def test_snapshot_path(self):
        evil = dict(rec(4), snapshot="../secret.png")
        self.assertNotEqual(H.snapshot_path_naive(self.d, evil).parent, self.d.resolve())
        self.assertIsNone(H.snapshot_path(self.d, "flyer", rec(4)))
        self.assertEqual(H.snapshot_path(self.d, "flyer", rec(4, snapshot=True)).name, "flyer.history-0004.png")

    def test_csv(self):
        p = self.d / "x.csv"
        H.write_csv(p, [rec(1, note="=1+2", settings=[["@SUM(A1)", "1"]])])
        text = p.read_text(encoding="utf-8-sig")
        self.assertIn("'=1+2", text)
        self.assertIn("'@SUM(A1)=1", text)
        self.assertEqual(H.csv_cell_naive("=1+2"), "=1+2")

    def test_cleanup(self):
        p = self.d / "a.png"
        p.write_bytes(b"x")
        H.cleanup([p, None, self.d / "none.png"])
        self.assertFalse(p.exists())


class Diff(unittest.TestCase):
    def test_diff(self):
        a = rec(1)
        b = rec(2, width=450, height=150, dpi=72.0, layers=["帯", "背景"])
        self.assertEqual(H.diff(None, a), ["はじめての記録です"])
        self.assertEqual(H.diff(a, b), ["大きさ 900x300 → 450x150px", "解像度 300 → 72dpi", "ふえたレイヤー：「帯」"])
        self.assertEqual(H.diff(b, a)[-1], "へったレイヤー：「帯」")
        self.assertEqual(H.diff(a, rec(2)), ["大きさ・解像度・レイヤーの名前は、前の記録と同じです"])


if __name__ == "__main__":
    unittest.main()
