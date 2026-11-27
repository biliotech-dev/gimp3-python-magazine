# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import videoio as V  # noqa: E402


def probe_json(fmt="mov,mp4,m4a,3gp,3g2,mj2", w=160, h=90, rate="30/1", dur="3.0", kind="video"):
    return json.dumps({"streams": [{"codec_type": kind, "width": w, "height": h, "avg_frame_rate": rate}],
                       "format": {"format_name": fmt, "duration": dur}})


class TestVideoIO(unittest.TestCase):
    def test_parse_probe_allows_only_video_formats(self):
        p = V.parse_probe(probe_json())
        self.assertEqual((p.demuxer, p.width, p.height, p.fps, p.duration), ("mov", 160, 90, 30.0, 3.0))
        self.assertEqual(V.parse_probe(probe_json("matroska,webm")).demuxer, "matroska")
        for fmt in ("concat", "hls", "image2", "lavfi", "tty"):
            with self.assertRaises(V.VideoError) as cm:
                V.parse_probe(probe_json(fmt))
            self.assertIn("この形式は読みません", str(cm.exception))
        for bad in ("", "{", probe_json(kind="audio"), probe_json(w=7681), probe_json(dur="nan"), probe_json(dur="0")):
            with self.assertRaises(V.VideoError):
                V.parse_probe(bad)

    def test_plan_extract_limits(self):
        p = V.parse_probe(probe_json(dur="60.0"))
        pl = V.plan_extract(p, 0.5, 1.0, 10)
        self.assertEqual((pl.frames, pl.delay_ms, pl.bytes), (10, 100, 10 * 160 * 90 * 4))
        self.assertEqual(V.plan_extract(p, 59.0, 0, 10).frames, 10)          # 長さ 0 は最後まで
        with self.assertRaises(V.VideoError) as cm:
            V.plan_extract(p, 0, 0, 30)                                        # 60 秒×30 = 1800 枚
        self.assertIn("1800 枚", str(cm.exception))
        big = V.parse_probe(probe_json(w=3840, h=2160, dur="60.0"))
        with self.assertRaises(V.VideoError) as cm:
            V.plan_extract(big, 0, 2.0, 10)                                    # 20 枚 × 33MB
        self.assertIn("512MiB", str(cm.exception))
        for args in ((60.0, 1, 10), (-1, 1, 10), (0, 1, 0), (0, 1, 61)):
            with self.assertRaises(V.VideoError):
                V.plan_extract(p, *args)

    def test_args_are_lists_with_file_prefix(self):
        p = V.parse_probe(probe_json())
        a = V.extract_args("ffmpeg", p, Path("/tmp/-x http:a%d.mp4"), V.plan_extract(p, 0, 1, 10))
        self.assertIsInstance(a, list)
        self.assertEqual(a[a.index("-i") + 1], "file:/tmp/-x http:a%d.mp4")
        self.assertEqual(a[a.index("-f") + 1], "mov")
        self.assertIn("-n", a)
        self.assertEqual(a[a.index("-protocol_whitelist") + 1], "file")
        e = V.encode_args("ffmpeg", "mp4", 100, "out.mp4")
        self.assertIn("pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p", e)
        self.assertEqual(e[e.index("-framerate") + 1], "1000/100")
        for kind, name in (("gif", "out.gif"), ("mp4", "../x.mp4"), ("mp4", "%d.mp4")):
            with self.assertRaises(V.VideoError):
                V.encode_args("ffmpeg", kind, 100, name)

    def test_format_whitelist(self):
        self.assertEqual(V.FORMAT_WHITELIST, "mov,matroska,gif,avi")
        p = V.parse_probe(probe_json())
        for a in (V.probe_args("ffprobe", Path("/tmp/a.mp4")), V.stream_args("ffprobe", Path("/tmp/a.mp4")),
                  V.extract_args("ffmpeg", p, Path("/tmp/a.mp4"), V.plan_extract(p, 0, 1, 10))):
            self.assertEqual(a[a.index("-format_whitelist") + 1], V.FORMAT_WHITELIST)
            self.assertLess(a.index("-format_whitelist"), a.index("-i") if "-i" in a else len(a) - 1)
        self.assertIn("この形式は読みません", V.probe_error("[concat @ 0x1] Format not on whitelist 'mov'"))
        self.assertIn("動画として読めませんでした", V.probe_error("Invalid data found when processing input"))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg がない")
    def test_probe_refuses_concat_before_opening(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10",
                            "-t", "0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(d / "clip.mp4")], check=True)
            (d / "present.mp4").write_text("ffconcat version 1.0\nfile clip.mp4\n", encoding="utf-8")
            r = subprocess.run(V.probe_args("ffprobe", d / "present.mp4"), capture_output=True, text=True,
                               stdin=subprocess.DEVNULL)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("この形式は読みません", V.probe_error(r.stderr))
            r = subprocess.run(V.probe_args("ffprobe", d / "clip.mp4"), capture_output=True, text=True,
                               stdin=subprocess.DEVNULL)
            self.assertEqual(V.parse_probe(r.stdout).demuxer, "mov")

    def test_check_input_resolves_linked_parent(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "dl").mkdir()
            (d / "dl" / "clip.mp4").write_bytes(b"x")
            os.symlink(d / "dl", d / "linkdir")              # 上のフォルダのリンク（Dropbox の形）は、本当の場所に直して使う
            real = Path(os.path.realpath(d / "dl" / "clip.mp4"))
            self.assertEqual(V.check_input(d / "dl" / "clip.mp4"), real)
            self.assertEqual(V.check_input(d / "linkdir" / "clip.mp4"), real)
            os.symlink(d / "dl" / "clip.mp4", d / "dl" / "l.mp4")
            with self.assertRaises(V.VideoError):           # ファイルそのもののリンクは断る
                V.check_input(d / "linkdir" / "l.mp4")

    def test_frame_steps(self):
        self.assertEqual(V.frame_steps([500, 100, 1000]), (100, [5, 1, 10]))
        self.assertEqual(V.frame_steps([10, 10]), (20, [1, 1]))                # 50 fps まで
        self.assertEqual(V.frame_steps([33, 66]), (33, [1, 2]))
        with self.assertRaises(V.VideoError):
            V.frame_steps([])
        with self.assertRaises(V.VideoError):
            V.frame_steps([60000] * 3 + [20])
        self.assertEqual((V.even(101), V.even(100)), (102, 100))

    def test_inputs_and_tools(self):
        with tempfile.TemporaryDirectory() as d:
            v = Path(d) / "a.mp4"
            v.write_bytes(b"x")
            (Path(d) / "a.txt").write_bytes(b"x")
            os.symlink(v, Path(d) / "l.mp4")
            self.assertEqual(V.check_input(v), v.resolve())
            for bad in ("a.txt", "l.mp4", "none.mp4"):
                with self.assertRaises(V.VideoError):
                    V.check_input(Path(d) / bad)
            (Path(d) / "evil").write_bytes(b"")
            with self.assertRaises(V.VideoError):
                V.find_tools(str(Path(d) / "evil"))
            (Path(d) / "ffmpeg").write_bytes(b"")
            with self.assertRaises(V.VideoError):                            # ffprobe がない
                V.find_tools(str(Path(d) / "ffmpeg"))
            (Path(d) / "ffprobe").write_bytes(b"")
            self.assertEqual(V.find_tools(str(Path(d) / "ffmpeg"))[1], str(Path(d) / "ffprobe"))
            for n in ("000002.png", "000001.png", "x.png", "1.png"):
                (Path(d) / n).write_bytes(b"")
            self.assertEqual([q.name for q in V.frame_files(Path(d))], ["000001.png", "000002.png"])
        self.assertEqual(V.short_stderr("a\n[x] /home/u/secret/dir/f.mp4: error\n"), "[x] f.mp4: error")


if __name__ == "__main__":
    unittest.main()
