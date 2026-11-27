# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-51〜4-55 の単体テスト（GIMP なしで動く）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import chatprep, clirunner, gitprep, plateblur, pngio, watchprep  # noqa: E402


class TestStep04Ops(unittest.TestCase):
    def test_gitprep_and_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual(gitprep.safe_stem("../CON"), "_CON")
            self.assertEqual(gitprep.naive_overwrite_gitattr(p), p / ".gitattributes")
            rows = gitprep.summary_rows("a_preview.png", b"PNG", 80, 60)
            self.assertEqual(rows[1][1], "80×60")
            with self.assertRaises(gitprep.GitPrepError):
                gitprep.refuse_git_exec()
            old = os.environ.get("GPM_AI_ALLOW_REAL_CALLS")
            os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
            try:
                with self.assertRaises(Exception):
                    gitprep.refuse_real_model(None)
            finally:
                if old is None:
                    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
                else:
                    os.environ["GPM_AI_ALLOW_REAL_CALLS"] = old

    def test_watchprep_same_dir_and_scan(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            in_d = p / "in"
            out_d = p / "out"
            in_d.mkdir()
            out_d.mkdir()
            raw = pngio.write(4, 4, 4, [bytes([80, 120, 160, 255] * 4) for _ in range(4)])
            (in_d / "a.png").write_bytes(raw)
            os.symlink(in_d / "a.png", in_d / "link.png")
            items = watchprep.scan_inbox(in_d, out_d)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["size"], "4×4")
            self.assertEqual(watchprep.naive_same_dir(in_d, "a.png"), in_d / "a.png")
            with self.assertRaises(watchprep.WatchPrepError):
                watchprep.scan_inbox(in_d, in_d)
            with self.assertRaises(watchprep.WatchPrepError):
                watchprep.refuse_daemon()

    def test_clirunner_plan_and_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            in_d = p / "src"
            out_d = p / "dst"
            in_d.mkdir()
            out_d.mkdir()
            rec = p / "batch.json"
            rec.write_text('{"steps":[{"do":"resize","long_edge":40}],"output":{"format":"png"}}', encoding="utf-8")
            plan = clirunner.build_plan(rec, in_d, out_d, 80, 60)
            self.assertEqual(plan["planned_size"], "40×30")
            self.assertIsInstance(plan["argv"], list)
            self.assertIn("; rm", clirunner.naive_shell_line("x; rm"))
            with self.assertRaises(clirunner.CliRunnerError):
                clirunner.refuse_shell_exec()

    def test_chatprep_caption_and_refuse(self):
        self.assertEqual(chatprep.check_caption("新しいバナー案です"), "新しいバナー案です")
        with self.assertRaises(chatprep.ChatPrepError):
            chatprep.check_caption("@everyone 見てください")
        with self.assertRaises(chatprep.ChatPrepError):
            chatprep.check_caption("https://hooks.slack.com/services/AAA")
        self.assertTrue(chatprep.naive_embed_webhook("https://example.invalid/hook/123").endswith("..."))
        with self.assertRaises(chatprep.ChatPrepError):
            chatprep.refuse_webhook_send()

    def test_plateblur_mosaic_and_refuse(self):
        w, h = 16, 16
        px = bytearray([200, 200, 200, 255] * (w * h))
        for y in range(4, 12):
            for x in range(4, 12):
                i = (y * w + x) * 4
                px[i:i + 4] = bytes((20 if (x + y) % 2 == 0 else 220, 40, 60, 255))
        res = plateblur.mosaic_rgba(bytes(px), w, h, 4, 4, 8, 8, tile=8)
        self.assertEqual(res[(4 * w + 4) * 4:(4 * w + 4) * 4 + 4], res[(11 * w + 11) * 4:(11 * w + 11) * 4 + 4])
        self.assertEqual(res[0:4], bytes((200, 200, 200, 255)))
        self.assertEqual(plateblur.naive_skip_check(0, 0), "隠しました（枠 0×0）")
        with self.assertRaises(plateblur.PlateBlurError):
            plateblur.refuse_detector()


if __name__ == "__main__":
    unittest.main()
