# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-16 レイヤーカンプ（core.layercomp）の単体テスト。GIMP なしで動く。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように
from gpm_core import layercomp as C


def st(name="a", visible=True, x=0, y=0, opacity=100.0):
    return {"name": name, "visible": visible, "x": x, "y": y, "opacity": opacity}


def data_with(layers):
    return {"format": C.FORMAT, "version": 1, "comps": [{"name": "x", "layers": layers}]}


class Check(unittest.TestCase):
    def test_round_trip(self):
        d, replaced = C.put(C.empty(), "案A", {4: st("赤"), 5: st("青", visible=False)})
        self.assertFalse(replaced)
        d, replaced = C.put(d, "案A", {4: st("赤", visible=False)})
        self.assertTrue(replaced)
        d, _ = C.put(d, "案B", {4: st("赤")})
        back = C.load_bytes(C.dump_bytes(d))
        self.assertEqual([c["name"] for c in back["comps"]], ["案A", "案B"])
        self.assertEqual(back["comps"][0]["layers"], {"4": st("赤", visible=False)})

    def test_traps(self):
        good = json.dumps(data_with({"2": st()}))
        for raw, msg in ((good.replace("100.0", "NaN"), "NaN"), (good.replace("100.0", "Infinity"), "Infinity"),
                         (good.replace('"x": 0', '"x": 10000000'), "範囲の外"),
                         (good.replace('"x": 0', '"x": ' + "9" * 5000), "長すぎ"),
                         (good.replace('"x": 0', '"x": 1.5'), "整数"),
                         (good.replace('"visible": true', '"visible": 1'), "true か false"),
                         (good.replace('"opacity": 100.0', '"opacity": 101'), "不透明度"),
                         (good.replace('"2"', '"-2"'), "番号"), (good.replace('"2"', '"²"'), "番号"),
                         (good.replace('"2"', '"99999999999"'), "番号"),
                         (good[:-1] + ', "run": "x"}', "項目"), ('{"a": 1, "a": 2}', "2 回"),
                         (good.replace('"name": "x"', '"name": "x\\ny"'), "見えない文字"),
                         ("[" * 100000 + "]" * 100000, "大きすぎ"), ("[" * 30000 + "]" * 30000, "入れ子"),
                         ("{", "壊れて")):
            with self.assertRaisesRegex(C.CompError, msg, msg=raw[:60]):
                C.load_bytes(raw.encode("utf-8"))
        with self.assertRaisesRegex(C.CompError, "UTF-8"):
            C.load_bytes(b"\xff\xfe")
        C.load_bytes(good.encode())

    def test_hidden_chars_and_keys(self):
        good = json.dumps(data_with({"7": st()}))
        bad_cases = ((good.replace('"7"', '"07"'), "先頭の 0"),
                     (json.dumps(data_with({"7": st(), "07": st()})), "先頭の 0"),
                     (good.replace('"name": "a"', '"name": "\\u202egnp.exe"'), "見えない文字"),
                     (good.replace('"name": "a"', '"name": "a\\u0000b"'), "見えない文字"),
                     (good.replace('"name": "x"', '"name": "\\u202ekcod"'), "見えない文字"))
        for raw, msg in bad_cases:
            with self.assertRaisesRegex(C.CompError, msg, msg=raw[60:120]):
                C.load_bytes(raw.encode("utf-8"))
        with self.assertRaisesRegex(C.CompError, "見えない文字"):
            C.check_name("案\u200bA")

    def test_size_before_decode(self):
        C.check_size(C.MAX_BYTES)
        with self.assertRaisesRegex(C.CompError, "64KB"):
            C.check_size(C.MAX_BYTES + 1)

    def test_verify(self):
        changes = [(1, {"x": 70, "y": 70, "opacity": 40.0}), (2, {"visible": False}), (3, {"visible": True})]
        before = {1: st("A", x=10, y=10), 2: st("B"), 3: st("C", visible=False)}
        after = {1: st("A", x=10, y=10, opacity=40.0), 2: st("B"), 3: st("C")}
        real, stuck = C.verify(changes, before, after)
        self.assertEqual((real, stuck), ([1, 3], ["A", "B"]))
        self.assertEqual(C.names(["a\u202eb", "c"]), "a?b・c")
        self.assertTrue(C.names([str(i) for i in range(15)]).endswith("ほか 5 枚"))

    def test_limits(self):
        with self.assertRaisesRegex(C.CompError, "長すぎ"):
            C.check_name("あ" * 61)
        with self.assertRaisesRegex(C.CompError, "書いてください"):
            C.check_name("  ")
        d = C.empty()
        for i in range(C.MAX_COMPS):
            d, _ = C.put(d, f"c{i}", {1: st()})
        with self.assertRaisesRegex(C.CompError, "30 個まで"):
            C.put(d, "もう 1 つ", {1: st()})
        big = {i: st("x" * 200) for i in range(1, 400)}
        d2, _ = C.put(C.empty(), "大", big)
        with self.assertRaisesRegex(C.CompError, "入りません"):
            C.dump_bytes(d2)

    def test_plan(self):
        comp = {"name": "案A", "layers": {"4": st("赤"), "5": st("青", visible=False), "6": st("見出し", x=20, y=20)}}
        now = {4: st("赤", visible=False), 5: st("青"), 7: st("足した")}
        changes, missing, untouched = C.plan(comp, now)
        self.assertEqual(changes, [(4, {"visible": True}), (5, {"visible": False})])
        self.assertEqual((missing, untouched), (["見出し"], 1))
        with self.assertRaisesRegex(C.CompError, "いまあるもの：案A"):
            C.find({"comps": [comp]}, "案C")


if __name__ == "__main__":
    unittest.main()
