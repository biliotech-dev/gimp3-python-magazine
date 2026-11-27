# SPDX-License-Identifier: MIT
"""ステップ4-41〜4-45 の共通部品（GIMP なし）。"""
import os
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))

from gpm_core import altmemo as A
from gpm_core import bantext as B
from gpm_core import nameplan as N
from gpm_core import pngio
from gpm_core import rubylay as R
from gpm_core import safety
from gpm_core import tategu as T


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb, a=255):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


def write_png(path: Path, data: bytes, w: int, h: int) -> None:
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    path.write_bytes(pngio.write(w, h, 4, rows))


class TestTategu(unittest.TestCase):
    def test_punct_and_explicit_tcy_not_flat(self):
        cells = T.layout("第[12]回、", 100, 20, 24)
        self.assertEqual([(c.text, c.kind) for c in cells],
                         [("第", "char"), ("12", "tcy"), ("回", "char"), ("、", "punct")])
        # 句読点は右上に寄る
        self.assertGreater(cells[3].x, cells[0].x)
        self.assertLess(cells[3].y, 20 + 3 * int(round(24 * 1.15)))
        # 囲まない数字は自動で縦中横にしない
        plain = T.layout("12", 100, 20, 24)
        self.assertEqual([c.kind for c in plain], ["char", "char"])
        # 失敗見本は全部同じ x
        naive = T.naive_flat("第1回、", 100, 20, 24)
        self.assertEqual(len({c.x for c in naive}), 1)
        with self.assertRaises(T.TateguError):
            T.refuse_auto_tcy()
        with self.assertRaises(T.TateguError):
            T.tokenize("[123]")
        self.assertIn("自動では出さない", T.describe(cells))


class TestRubyLay(unittest.TestCase):
    def test_pairs_above_base_not_overlap(self):
        pairs = R.parse_pairs("写真|しゃしん、手元|てもと")
        self.assertEqual([(p.base, p.ruby) for p in pairs], [("写真", "しゃしん"), ("手元", "てもと")])
        placed = R.layout_measured(pairs, [(48, 40), (48, 30)], 20, 60, 24)
        bases = [p for p in placed if p.kind == "base"]
        rubies = [p for p in placed if p.kind == "ruby"]
        self.assertEqual(len(bases), 2)
        self.assertEqual(len(rubies), 2)
        # ルビは親文字より上（y が小さい）
        self.assertLess(rubies[0].y, bases[0].y)
        # 失敗見本は親文字と同じ高さに重なる
        naive = R.naive_overlap(pairs, 20, 60, 24)
        self.assertEqual(naive[0].y, naive[1].y)
        with self.assertRaises(R.RubyError) as ctx:
            R.refuse_dict()
        self.assertIn("pykakasi", str(ctx.exception))
        self.assertIn("自動では引かない", R.describe(pairs))


class TestAltMemo(unittest.TestCase):
    def test_measure_and_refuse_real_ai(self):
        data = solid(40, 20, (220, 60, 60))
        info = A.measure(data, 40, 20, "=SUM(1,1)")
        self.assertEqual(info["size"], "40×20")
        self.assertEqual(info["aspect"], "横長")
        self.assertEqual(info["tint"], "赤み")
        self.assertIn("要記入", info["alt_draft"])
        csv_txt = A.build_csv([info])
        # CSV 式インジェクション対策（先頭の = がそのまま残らない）
        self.assertNotIn("\n=SUM", csv_txt)
        sent = []
        A.naive_would_send("https://api.example/v1", sent)
        self.assertEqual(sent, ["https://api.example/v1"])
        with self.assertRaises(A.AltMemoError):
            A.refuse_caption()
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception) as ctx:
                A.refuse_real_model(None)
            self.assertIn("GPM_AI_ALLOW_REAL_CALLS", str(ctx.exception))
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)


class TestBanText(unittest.TestCase):
    def test_patch_covers_box_not_transparent(self):
        # 青い地に、白い枠の中へ赤い古い文字
        data = solid(40, 30, (40, 80, 180))
        data = blit(data, 40, 30, 8, 8, 24, 12, (220, 40, 40))
        patch, rgb = B.make_patch(data, 40, 30, 8, 8, 24, 12)
        self.assertEqual(rgb, (40, 80, 180))
        i = (12 * 40 + 16) * 4
        self.assertEqual(list(patch[i:i + 4]), [40, 80, 180, 255])
        # 枠の外は透明
        self.assertEqual(patch[3], 0)
        naive = B.naive_no_cover(data, 40, 30, 8, 8, 24, 12)
        self.assertEqual(naive[i + 3], 0)
        with self.assertRaises(B.BanTextError):
            B.refuse_translate()
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            with self.assertRaises(Exception) as ctx:
                B.refuse_real_model(None)
            self.assertIn("GPM_AI_ALLOW_REAL_CALLS", str(ctx.exception))
        finally:
            os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)


class TestNamePlan(unittest.TestCase):
    def test_plan_csv_not_rename(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            write_png(p / "a.png", solid(40, 20, (240, 240, 240)), 40, 20)
            write_png(p / "b.png", solid(20, 30, (30, 30, 30)), 20, 30)
            rows = N.plan_folder(p)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["new_name"], "01_wide_40x20_light.png")
            self.assertEqual(rows[1]["new_name"], "02_tall_20x30_dark.png")
            # 元のファイル名は変わっていない
            self.assertTrue((p / "a.png").is_file())
            self.assertTrue((p / "b.png").is_file())
            self.assertEqual(N.naive_unsafe_name("../CON.png"), "../CON.png")
            self.assertNotIn("..", safety.safe_filename("../CON"))
            with self.assertRaises(N.NamePlanError):
                N.refuse_auto_rename()
            link = p / "link.png"
            link.symlink_to(p / "a.png")
            rows2 = N.plan_folder(p)
            self.assertEqual(len(rows2), 2)


if __name__ == "__main__":
    unittest.main()
