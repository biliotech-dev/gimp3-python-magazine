# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-4 背景を消す：pngio と ai_runner（偽の相手だけ。ネットなし・キーなし・本物の rembg は動かさない）
import os, struct, sys, tempfile, unittest, zlib
from pathlib import Path
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import ai_guard, ai_runner, pngio

OFF = ai_guard.Budget.from_env({})
ON = ai_guard.Budget.from_env({ai_guard.ENV_ALLOW: "1"})


def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))


def scene(w=20, h=12):
    """白い背景に、黒い四角（縁は灰色）。"""
    px = [[(255, 255, 255, 255)] * w for _ in range(h)]
    for y in range(3, h - 3):
        for x in range(5, w - 5):
            edge = y in (3, h - 4) or x in (5, w - 6)
            px[y][x] = (200, 200, 200, 255) if edge else (20, 20, 20, 255)
    return px


class PngIo(unittest.TestCase):
    def test_round_trip(self):
        rows = [bytes(range(i, i + 12)) for i in range(2)]
        self.assertEqual(pngio.read(pngio.write(3, 2, 4, rows)), (3, 2, 4, rows))

    def test_bomb_header_refused_before_inflate(self):
        ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 30000, 30000, 8, 6, 0, 0, 0))
        data = b"\x89PNG\r\n\x1a\n" + ihdr + chunk(b"IDAT", zlib.compress(b"\0" * 1000)) + chunk(b"IEND", b"")
        with self.assertRaises(pngio.PngError):
            pngio.read(data)

    def test_not_png(self):
        with self.assertRaises(pngio.PngError):
            pngio.read(b"GIF89a....")


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        px = scene()
        rows = [bytes(v for p in line for v in p) for line in px]
        (self.tmp / "in.png").write_bytes(pngio.write(20, 12, 4, rows))

    def test_solid_needs_no_opt_in(self):
        ai_runner.Runner(ai_runner.SolidBackground(), OFF).segment(self.tmp / "in.png", self.tmp / "m.png")
        m = ai_runner.read_mask((self.tmp / "m.png").read_bytes(), 20, 12)
        self.assertEqual((m[0][0], m[6][10]), (0, 255))

    def test_real_provider_refused_without_opt_in(self):
        class Real:
            is_real = True
        with self.assertRaises(ai_guard.RealCallsNotAllowed):
            ai_runner.Runner(Real(), OFF)

    def test_stops_after_first_error_without_retry(self):
        class Broken:
            is_real, calls = False, 0
            def segment(self, src, dst, t):
                Broken.calls += 1
                raise OSError("boom")
        r = ai_runner.Runner(Broken(), OFF)
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "m.png")
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "m.png")
        self.assertEqual(Broken.calls, 1)

    def test_call_cap(self):
        r = ai_runner.Runner(ai_runner.SolidBackground(), OFF)
        for _ in range(OFF.max_calls):
            r.segment(self.tmp / "in.png", self.tmp / "m.png")
        with self.assertRaises(ai_guard.BudgetExceeded):
            r.segment(self.tmp / "in.png", self.tmp / "m.png")

    def test_bad_threshold(self):
        for t in (0, 200, True, "40"):
            with self.assertRaises(ai_runner.AiRunnerError):
                ai_runner.SolidBackground(t)


class Rembg(unittest.TestCase):
    """本物の rembg は動かさない。偽の実行ファイル（Python の小さな台本）で、渡し方だけ確かめる。"""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = {"HOME": str(self.tmp), "PATH": os.environ.get("PATH", ""),
                    "WITHOUTBG_API_KEY": "dummy-not-a-key", "MODEL_CHECKSUM_DISABLED": "1"}
        self.exe = self.tmp / "fake-rembg"
        self.exe.write_text("#!" + sys.executable + "\n"
                            "import os, sys, json\n"
                            "open(sys.argv[-1] + '.json', 'w').write(json.dumps([sys.argv[1:], sorted(os.environ)]))\n"
                            "sys.exit(3)\n")
        self.exe.chmod(0o755)

    def model(self, name="u2net"):
        p = self.tmp / ".rembg" / "models" / name / f"{name}.onnx"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"x")

    def test_default_bria_model_refused(self):
        with self.assertRaises(ai_runner.AiRunnerError):
            ai_runner.RembgCommand(str(self.exe), "bria-rmbg", self.env)

    def test_cloud_model_refused(self):
        with self.assertRaises(ai_runner.AiRunnerError):
            ai_runner.RembgCommand(str(self.exe), "withoutbg", self.env)

    def test_missing_model_file_refused(self):
        with self.assertRaises(ai_runner.AiRunnerError) as c:
            ai_runner.RembgCommand(str(self.exe), "u2net", self.env)
        self.assertIn("ダウンロードさせません", str(c.exception))

    def test_relative_exe_refused(self):
        self.model()
        with self.assertRaises(ai_runner.AiRunnerError):
            ai_runner.RembgCommand("rembg", "u2net", self.env)

    def test_model_places(self):
        self.model()
        self.assertTrue(ai_runner.model_file("u2net", self.env))
        legacy = self.tmp / ".u2net" / "birefnet-general.onnx"
        legacy.parent.mkdir()
        legacy.write_bytes(b"x")
        self.assertEqual(ai_runner.model_file("birefnet-general", self.env), legacy)

    def test_needs_opt_in_then_stops_on_error_and_scrubs_env(self):
        self.model()
        p = ai_runner.RembgCommand(str(self.exe), "u2net", self.env)
        with self.assertRaises(ai_guard.RealCallsNotAllowed):
            ai_runner.Runner(p, OFF)
        r = ai_runner.Runner(p, ON)
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "out.png")
        import json
        args, keys = json.loads((self.tmp / "out.png.json").read_text())
        self.assertEqual(args[:4], ["i", "-om", "-m", "u2net"])
        self.assertNotIn("WITHOUTBG_API_KEY", keys)
        self.assertNotIn("MODEL_CHECKSUM_DISABLED", keys)
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "out.png")


class Mask(unittest.TestCase):
    def test_wrong_size_refused(self):
        data = pngio.write(4, 4, 1, [bytes(4)] * 4)
        with self.assertRaises(ai_runner.AiRunnerError):
            ai_runner.read_mask(data, 5, 4)

    def test_alpha_used_when_rgba(self):
        data = pngio.write(2, 1, 4, [bytes([0, 0, 0, 255, 255, 255, 255, 0])])
        self.assertEqual(ai_runner.read_mask(data, 2, 1), [bytes([255, 0])])

    def test_naive_brightness_loses_black_product(self):
        px = scene()
        m = ai_runner.solid_mask(px)
        cut = [[(r, g, b, v) for (r, g, b, _a), v in zip(line, mline)] for line, mline in zip(px, m)]
        self.assertEqual(m[6][10], 255)
        self.assertLess(ai_runner.mask_from_cutout_naive(cut)[6][10], 30)

    def test_soft_has_less_fringe(self):
        px = scene()
        hard = ai_runner.fringe_count(px, ai_runner.solid_mask(px, soft=False))
        soft = ai_runner.fringe_count(px, ai_runner.solid_mask(px))
        self.assertGreater(hard, 0)
        self.assertEqual(soft, 0)

    def test_inference_size(self):
        self.assertEqual(ai_runner.inference_size(3000, 2000), (1024, 683))
        self.assertEqual(ai_runner.inference_size(800, 600), (800, 600))


if __name__ == "__main__":
    unittest.main()
