# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# ステップ3-7 拡大：upscale（偽の実行ファイルだけ。ネットなし・キーなし・本物の Real-ESRGAN は動かさない）
import hashlib, json, os, sys, tempfile, unittest
from pathlib import Path
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import ai_guard, ai_runner, pngio, upscale

OFF = ai_guard.Budget.from_env({})
ON = ai_guard.Budget.from_env({ai_guard.ENV_ALLOW: "1"})


class Plan(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(upscale.plan(1000, 800, 4), (4000, 3200))
        self.assertEqual(upscale.plan(120, 80, 2), (240, 160))

    def test_refused_before_making(self):
        with self.assertRaises(upscale.UpscaleError) as c:
            upscale.plan(4000, 3000, 4)
        self.assertIn("192,000,000", str(c.exception))
        with self.assertRaises(upscale.UpscaleError):
            upscale.plan(8000, 100, 4)            # 一辺 32000px
        for bad in (1, 5, True, 2.0):
            with self.assertRaises(upscale.UpscaleError):
                upscale.plan(10, 10, bad)

    def test_sharp_and_halo(self):
        self.assertEqual(upscale.check_sharp(0.5), 0.5)
        for bad in (-0.1, 1.5, True, "1"):
            with self.assertRaises(upscale.UpscaleError):
                upscale.check_sharp(bad)
        self.assertEqual(upscale.halo([90, 170], [88, 172, 79, 176]), (2, 11))

    def test_ai_input_limit(self):
        upscale.check_ai_input(2048, 1000)
        with self.assertRaises(upscale.UpscaleError):
            upscale.check_ai_input(2049, 10)


class Result(unittest.TestCase):
    def test_header_only(self):
        data = pngio.write(6, 4, 3, [bytes(18)] * 4)
        self.assertEqual(upscale.check_result(data[:64], 6, 4), (6, 4, 3))
        with self.assertRaises(upscale.UpscaleError):
            upscale.check_result(data[:64], 12, 8)      # 2 倍を頼んだのに、元の大きさのまま
        with self.assertRaises(upscale.UpscaleError):
            upscale.check_result(b"GIF89a" + bytes(60), 6, 4)

    def test_huge_header_does_not_inflate(self):
        data = bytearray(pngio.write(1, 1, 3, [bytes(3)]))
        data[16:24] = (100000).to_bytes(4, "big") * 2
        self.assertEqual(upscale.png_size(bytes(data[:64]))[:2], (100000, 100000))
        with self.assertRaises(upscale.UpscaleError):
            upscale.check_result(bytes(data[:64]), 2, 2)


class Pixel(unittest.TestCase):
    def test_copy_drops_alpha_keeps_color(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "a.png").write_bytes(pngio.write(2, 1, 4, [bytes([1, 2, 3, 0, 9, 9, 9, 255])]))
        r = ai_runner.Runner(upscale.PixelCopy(2), OFF)          # 手元の計算なので許可は要らない
        r.segment(tmp / "a.png", tmp / "b.png")
        w, h, ch, rows = pngio.read((tmp / "b.png").read_bytes())
        self.assertEqual((w, h, ch), (4, 2, 3))
        self.assertEqual(rows[1], bytes([1, 2, 3, 1, 2, 3, 9, 9, 9, 9, 9, 9]))


class RealEsrgan(unittest.TestCase):
    """本物は動かさない。偽の実行ファイル（Python の小さな台本）で、渡し方だけ確かめる。"""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = {"HOME": str(self.tmp), "PATH": os.environ.get("PATH", ""),
                    "REPLICATE_API_TOKEN": "dummy-not-a-key"}
        self.exe = self.tmp / "fake-realesrgan"
        self.exe.write_text("#!" + sys.executable + "\n"
                            "import os, sys, json\n"
                            "out = sys.argv[sys.argv.index('-o') + 1]\n"
                            "open(out + '.json', 'w').write(json.dumps([sys.argv[1:], sorted(os.environ)]))\n"
                            "sys.exit(3)\n")
        self.exe.chmod(0o755)
        self.models = self.tmp / "models"
        self.models.mkdir()
        (self.models / "realesrgan-x4plus.param").write_text("p")
        (self.models / "realesrgan-x4plus.bin").write_bytes(b"weights")
        self.sha = hashlib.sha256(b"weights").hexdigest()

    def make(self, **kw):
        a = dict(exe=str(self.exe), model="realesrgan-x4plus", scale=4, model_dir=str(self.models),
                 sha256=self.sha, env=self.env)
        a.update(kw)
        return upscale.RealEsrganCommand(**a)

    def test_unknown_model_and_scale_refused(self):
        with self.assertRaises(upscale.UpscaleError):
            self.make(model="realesrgan-x4plus-anime")
        with self.assertRaises(upscale.UpscaleError) as c:
            self.make(scale=2)
        self.assertIn("4", str(c.exception))

    def test_relative_paths_refused(self):
        with self.assertRaises(upscale.UpscaleError):
            self.make(exe="realesrgan-ncnn-vulkan")
        with self.assertRaises(upscale.UpscaleError):
            self.make(model_dir="models")

    def test_missing_model_not_downloaded(self):
        (self.models / "realesrgan-x4plus.param").unlink()
        with self.assertRaises(upscale.UpscaleError) as c:
            self.make()
        self.assertIn("ダウンロードさせません", str(c.exception))

    def test_sha256_must_match(self):
        with self.assertRaises(upscale.UpscaleError):
            self.make(sha256="")
        with self.assertRaises(upscale.UpscaleError) as c:
            self.make(sha256="0" * 64)
        self.assertIn("違います", str(c.exception))
        self.make(sha256=self.sha.upper())

    def test_animevideov3_reads_per_scale_files(self):
        with self.assertRaises(upscale.UpscaleError) as c:      # 倍率なしの名前だけでは足りない
            (self.models / "realesr-animevideov3.param").write_text("p")
            (self.models / "realesr-animevideov3.bin").write_bytes(b"weights")
            self.make(model="realesr-animevideov3", scale=2)
        self.assertIn("realesr-animevideov3-x2.param", str(c.exception))
        (self.models / "realesr-animevideov3-x2.param").write_text("p")
        (self.models / "realesr-animevideov3-x2.bin").write_bytes(b"x2-weights")
        with self.assertRaises(upscale.UpscaleError):           # SHA256 は倍率つきの .bin で確かめる
            self.make(model="realesr-animevideov3", scale=2)
        p = self.make(model="realesr-animevideov3", scale=2, sha256=hashlib.sha256(b"x2-weights").hexdigest())
        self.assertEqual(p.scale, 2)
        self.assertEqual([f.name for f in upscale.model_files(self.models, "realesrgan-x4plus", 4)],
                         ["realesrgan-x4plus.param", "realesrgan-x4plus.bin"])

    def test_needs_opt_in_then_stops_on_error_and_scrubs_env(self):
        p = self.make()
        with self.assertRaises(ai_guard.RealCallsNotAllowed):
            ai_runner.Runner(p, OFF)
        r = ai_runner.Runner(p, ON)
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "out.png")
        args, keys = json.loads((self.tmp / "out.png.json").read_text())
        self.assertEqual(args, ["-i", str(self.tmp / "in.png"), "-o", str(self.tmp / "out.png"),
                                "-n", "realesrgan-x4plus", "-s", "4", "-m", str(self.models), "-f", "png"])
        self.assertNotIn("REPLICATE_API_TOKEN", keys)
        with self.assertRaises(ai_guard.GuardStopped):
            r.segment(self.tmp / "in.png", self.tmp / "out.png")


if __name__ == "__main__":
    unittest.main()
