# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import droplet as D
from gpm_core import droplet_job, droplet_run
from gpm_core.droplet import DropletError

ACTION = json.dumps({"format": "gpm-action", "version": 1, "name": "m",
                     "steps": [{"op": "gegl:pixelize", "values": {"size-x": 8}}]})
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x02\x08\x02\x00\x00\x00"
       + b"\x00" * 20)


class ExecTest(unittest.TestCase):
    def test_plain_stays(self):
        self.assertEqual(D.exec_arg("/usr/bin/python3"), "/usr/bin/python3")

    def test_reserved_is_quoted(self):
        self.assertEqual(D.exec_arg("/a b/run.py"), '"/a b/run.py"')
        self.assertEqual(D.exec_arg("/x/$HOME"), '"/x/\\\\$HOME"')
        self.assertEqual(D.exec_arg('/x/"q"'), '"/x/\\\\"q\\\\""')

    def test_percent_and_backslash(self):
        self.assertEqual(D.exec_arg("/x/100%"), "/x/100%%")
        self.assertEqual(D.exec_arg("/x/a\\b"), '"/x/a\\\\\\\\b"')

    def test_control_rejected(self):
        for bad in ("/a\nb", "/a\tb\x01"):
            with self.assertRaises(DropletError):
                D.exec_arg(bad)

    def test_line_ends_with_files(self):
        self.assertEqual(D.exec_line(["/usr/bin/python3", "/d d/r.py"]), '/usr/bin/python3 "/d d/r.py" %F')
        self.assertEqual(D.exec_line_naive(["/usr/bin/python3", "/d d/r.py"]), "/usr/bin/python3 /d d/r.py %F")

    def test_label_newline_rejected(self):
        with self.assertRaises(DropletError):
            D.desktop_entry("m", "a\nExec=/bin/sh", ["/usr/bin/python3"])


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.gimp = sys.executable

    def tearDown(self):
        self.tmp.cleanup()

    def test_names(self):
        self.assertEqual(D.check_name(" mosaic-2 "), "mosaic-2")
        for bad in ("My Droplet", "a", "2abc", "a_b", "a" * 41, "con", "lpt1"):
            with self.assertRaises(DropletError):
                D.check_name(bad)

    def test_gimp(self):
        self.assertEqual(D.check_gimp([self.gimp]), [self.gimp])
        for bad in (["gimp"], ["/no/such/gimp"], [self.gimp, "-b", "x;y"], [self.gimp, "--batch=evil code"]):
            with self.assertRaises(DropletError):
                D.check_gimp(bad)

    def test_config_round_trip(self):
        cfg = D.make_config("mo", [self.gimp], self.dir)
        self.assertEqual(D.load_config(json.dumps(cfg)), cfg)

    def test_config_rejects(self):
        cfg = D.make_config("mo", [self.gimp], self.dir)
        for change in ({"extra": 1}, {"quality": True}, {"max_files": 10 ** 6}, {"export": "gif"},
                       {"output": "rel/dir"}, {"version": 2}):
            bad = dict(cfg, **change)
            with self.assertRaises(DropletError):
                D.load_config(json.dumps(bad))
        with self.assertRaises(DropletError):
            D.load_config(json.dumps(cfg).replace('"quality": 90', '"quality": NaN'))
        with self.assertRaises(DropletError):
            D.load_config(" " * 20000)

    def test_output_symlink_rejected(self):
        (self.dir / "real").mkdir()
        os.symlink(self.dir / "real", self.dir / "link")
        with self.assertRaises(DropletError):
            D.make_config("mo", [self.gimp], self.dir / "link")

    def test_write_and_cleanup(self):
        core = Path(D.__file__).parent
        d = D.write_droplet(self.dir, "mo", "M", [self.gimp], self.dir, ACTION, core, "/usr/bin/python3")
        self.assertEqual(d.name, "mo-droplet")
        self.assertTrue(os.access(d / D.LAUNCHER_NAME, os.X_OK))
        self.assertEqual((d / D.LAUNCHER_NAME).read_text(encoding="utf-8"), D.LAUNCHER)
        d2 = D.write_droplet(self.dir, "mo", "M", [self.gimp], self.dir, ACTION, core, "/usr/bin/python3")
        self.assertEqual(d2.name, "mo-droplet (2)")
        with self.assertRaises(Exception):
            D.write_droplet(self.dir, "mo", "M", [self.gimp], self.dir, ACTION, self.dir / "no-core", "/usr/bin/python3")
        self.assertFalse((self.dir / "mo-droplet (3)").exists())
        with self.assertRaises(Exception):
            D.write_droplet(self.dir, "mo", "M", [self.gimp], self.dir, "{", core, "/usr/bin/python3")
        with self.assertRaises(DropletError):
            D.write_droplet(self.dir, "mo", "M", [self.gimp], self.dir, ACTION, core, "python3")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_files(self):
        good = self.dir / "it's.png"
        good.write_bytes(PNG)
        big = self.dir / "big.png"
        big.write_bytes(PNG + b"\0" * 2000)
        txt = self.dir / "a.txt"
        txt.write_text("x")
        os.symlink(good, self.dir / "link.png")
        ok, notes = droplet_run.check_files([str(good), str(good), str(big), str(txt), str(self.dir / "link.png"),
                                             str(self.dir)], 10, 1000)
        self.assertEqual(ok, [good.resolve()])
        self.assertEqual(len(notes), 4)
        ok, notes = droplet_run.check_files([str(good)] * 3, 2, 10 ** 6)
        self.assertEqual(len(ok), 1)
        self.assertIn("2 個まで", notes[0])

    def test_command_has_no_names(self):
        cmd = droplet_run.gimp_command(["/g"])
        self.assertEqual(cmd[-1], "--quit")
        self.assertIn(droplet_run.BATCH_CODE, cmd)
        naive = droplet_run.gimp_command_naive(["/g"], [Path("/x/it's.png")])
        self.assertIn("it's.png", naive[-2])

    def test_timeout_capped(self):
        self.assertEqual(droplet_run.timeout_for(1), 120)
        self.assertEqual(droplet_run.timeout_for(1000), droplet_run.MAX_TIMEOUT)

    def test_job_strict(self):
        p = self.dir / "job.json"
        job = {"files": ["/a.png"], "output": "/o", "action": "/a.json", "export": "png", "quality": 90, "result": "/r"}
        p.write_text(json.dumps(job))
        self.assertEqual(droplet_job.load_job(str(p)), job)
        for bad in (dict(job, extra=1), dict(job, export="exe"), dict(job, files="/a.png"), dict(job, files=[1])):
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                droplet_job.load_job(str(p))

    def test_launcher_is_python(self):
        compile(D.LAUNCHER, "gpm-droplet-run.py", "exec")
        self.assertNotIn("subprocess", D.LAUNCHER)


if __name__ == "__main__":
    unittest.main()
