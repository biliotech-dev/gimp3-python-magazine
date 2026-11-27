# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from gpm_core import timelapse as T  # noqa: E402


class TestTimelapse(unittest.TestCase):
    def test_snap_folder(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            real = Path(os.path.realpath(d))
            self.assertEqual(T.snap_folder(d / "poster 100%.xcf"), real / "poster 100%-timelapse")
            for bad in ("", None):
                with self.assertRaises(T.TimelapseError):
                    T.snap_folder(bad)
            (d / "real").mkdir()
            os.symlink(d / "real", d / "a-timelapse")
            with self.assertRaises(T.TimelapseError):
                T.snap_folder(d / "a.xcf")
            os.symlink(d / "real", d / "linkdir")            # 保存したフォルダより上のリンクは、本当の場所に直す
            self.assertEqual(T.snap_folder(d / "linkdir" / "c.xcf"), real / "real" / "c-timelapse")
            os.symlink(d, d / "real" / "c-timelapse")      # 記録のフォルダがリンク（下のリンク）は断る
            with self.assertRaises(T.TimelapseError):
                T.snap_folder(d / "linkdir" / "c.xcf")
            (d / "b-timelapse").write_text("x")
            with self.assertRaises(T.TimelapseError):
                T.snap_folder(d / "b.xcf")

    def test_list_and_next_ignore_gaps_links_and_other_names(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self.assertEqual(T.next_snap(d).name, "0001.png")
            for n in ("0001.png", "0002.png", "0010.png", "3.png", "0004.PNG", "note.txt"):
                (d / n).write_bytes(b"x")
            os.symlink(d / "0001.png", d / "0011.png")
            self.assertEqual([p.name for p in T.list_snaps(d)], ["0001.png", "0002.png", "0010.png"])
            with self.assertRaises(T.TimelapseError):              # リンクの 0011 がある。上書きしない
                T.next_snap(d)
            (d / "0011.png").unlink()
            self.assertEqual(T.next_snap(d).name, "0011.png")
            (d / "9999.png").write_bytes(b"x")
            with self.assertRaises(T.TimelapseError):
                T.next_snap(d)

    def test_write_snap_does_not_follow_a_swapped_link(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(os.path.realpath(d))
            folder = T.snap_folder(d / "a.xcf")
            folder.mkdir()
            self.assertEqual(T.write_snap(folder, b"one").name, "0001.png")
            self.assertEqual(T.write_snap(folder, b"two").name, "0002.png")
            self.assertEqual((folder / "0002.png").read_bytes(), b"two")
            other = d / "other"
            other.mkdir()
            folder.rename(d / "moved")                        # 調べたあとで、記録のフォルダをリンクに入れかえる
            os.symlink(other, folder)
            with self.assertRaises(T.TimelapseError):
                T.write_snap(folder, b"evil")
            self.assertEqual(list(other.iterdir()), [])        # リンク先には書いていない
            with self.assertRaises(T.TimelapseError):
                T.write_snap(d / "moved", b"x" * (T.MAX_SNAP_BYTES + 1))

    def test_sizes(self):
        self.assertEqual(T.snap_size(800, 600), (800, 600))
        self.assertEqual(T.snap_size(4000, 3000), (1920, 1440))
        self.assertEqual(T.target_canvas([(64, 48), (48, 64), (101, 75)]), (102, 76))
        self.assertEqual(T.target_canvas([(4000, 3000), (3000, 4000)]), (1920, 1920))
        with self.assertRaises(T.TimelapseError):
            T.target_canvas([])
        self.assertEqual(T.place(48, 64, 64, 64), (48, 64, 8, 0))          # 伸ばさない
        self.assertEqual(T.place(4000, 3000, 1920, 1440), (1920, 1440, 0, 0))
        self.assertEqual(T.place(200, 100, 100, 100), (100, 50, 0, 25))

    def test_plan_delays(self):
        self.assertEqual(T.plan_delays(3, 200, 1000), ([200, 200, 1000], 200, [1, 1, 5]))
        self.assertEqual(T.plan_delays(2, 250, 100), ([250, 250], 250, [1, 1]))
        with self.assertRaises(T.TimelapseError):
            T.plan_delays(1, 200, 1000)
        self.assertEqual(T.output_name("/x/poster.xcf", ".mp4"), "poster-timelapse.mp4")


if __name__ == "__main__":
    unittest.main()
