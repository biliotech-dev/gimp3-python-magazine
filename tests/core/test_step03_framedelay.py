# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import framedelay as F  # noqa: E402


class TestFrameDelay(unittest.TestCase):
    def test_split_name(self):
        self.assertEqual(F.split_name("f1 (50ms) (100ms)(Replace) copy"), ("f1 copy", 50, "replace"))
        self.assertEqual(F.split_name("f (100 ms)"), ("f", 100, None))
        self.assertEqual(F.split_name("背景"), ("背景", None, None))

    def test_compose(self):
        self.assertEqual(F.compose("Frame (2)", 100, None), "Frame ［2］ (100ms)")
        self.assertEqual(F.compose("a (3", 100, "replace"), "a ［3 (100ms)(replace)")
        self.assertEqual(F.compose("見出し（青）", 80, "combine"), "見出し（青） (80ms)(combine)")
        self.assertEqual(F.compose("", 50, None), "フレーム (50ms)")

    def test_parse_delays(self):
        self.assertEqual(F.parse_delays("100", 3), [100, 100, 100])
        self.assertEqual(F.parse_delays("500、100 100", 3), [500, 100, 100])
        for text, n in (("", 2), ("100,200", 3), ("5", 1), ("60001", 1), ("1.5", 1), ("-10", 1)):
            with self.assertRaises(F.DelayError):
                F.parse_delays(text, n)
        with self.assertRaises(F.DelayError):
            F.parse_delays("100", F.MAX_FRAMES + 1)
        with self.assertRaises(F.DelayError):
            F.parse_delays("100", 0)

    def test_gif_rounding_and_plan(self):
        self.assertEqual([F.gif_ms(v) for v in (15, 25, 1004, 100)], [20, 30, 1000, 100])
        self.assertIsNone(F.gif_note(100))
        p = F.plan(["f (100 ms)", "Frame (2) (100ms)(combine)"], [15, 100], "keep")
        self.assertEqual([r[1] for r in p], ["f (15ms)", "Frame ［2］ (100ms)(combine)"])
        self.assertIn("20ms", p[0][3])
        self.assertEqual(F.plan(["a (combine)"], [100], "replace")[0][1], "a (100ms)(replace)")
        with self.assertRaises(F.DelayError):
            F.plan(["a"], [100], "bad")

    def test_readers(self):
        gce = lambda d, disp: b"\x21\xf9\x04" + bytes([disp << 2]) + struct.pack("<H", d) + b"\x00\x00"
        frame = b"\x2c" + b"\x00" * 8 + b"\x00" + b"\x02\x02\x4c\x01\x00"
        gif = b"GIF89a" + struct.pack("<HH", 1, 1) + b"\x80\x00\x00" + b"\x00" * 6 + gce(2, 2) + frame + gce(150, 1) + frame + b"\x3b"
        anmf = lambda d, f: b"ANMF" + struct.pack("<I", 16) + b"\x00" * 12 + d.to_bytes(3, "little") + bytes([f])
        body = b"WEBP" + anmf(15, 2) + anmf(1004, 0) + anmf(100, 1) + anmf(100, 3)
        webp = b"RIFF" + struct.pack("<I", len(body)) + body
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "a.gif").write_bytes(gif)
            (Path(t) / "a.webp").write_bytes(webp)
            (Path(t) / "x.gif").write_bytes(b"PNG")
            self.assertEqual(F.read_gif_frames(Path(t) / "a.gif"), [(20, 2), (1500, 1)])
            self.assertEqual(F.read_webp_frames(Path(t) / "a.webp"), [(15, 1, 0), (1004, 0, 0), (100, 0, 1), (100, 1, 1)])
            with self.assertRaises(F.DelayError):
                F.read_gif_frames(Path(t) / "x.gif")
            with self.assertRaises(F.DelayError):
                F.read_webp_frames(Path(t) / "x.gif")


if __name__ == "__main__":
    unittest.main()
