# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# -*- coding: utf-8 -*-
"""ステップ0のツール（verify_sha256.py・check_plugin.py）のテスト。"""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "code" / "step00" / "tools"


def run(script, *args):
    return subprocess.run([sys.executable, str(TOOLS / script), *map(str, args)],
                          capture_output=True, text=True, shell=False, timeout=60)


class TestVerify(unittest.TestCase):
    def test_match_and_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.bin"
            f.write_bytes(b"gimp" * 1000)
            good = hashlib.sha256(f.read_bytes()).hexdigest()
            self.assertEqual(run("verify_sha256.py", f, good).returncode, 0)
            self.assertEqual(run("verify_sha256.py", f, good.upper()).returncode, 0)
            bad = ("0" if good[0] != "0" else "1") + good[1:]
            self.assertEqual(run("verify_sha256.py", f, bad).returncode, 1)
            self.assertEqual(run("verify_sha256.py", f, "abc").returncode, 2)


class TestCheckPlugin(unittest.TestCase):
    def test_detects_problems(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad-plug"
            p.mkdir()
            (p / "bad-plug.py").write_text(
                "#!/usr/bin/env python3\nimport subprocess\nsubprocess.run('ls', shell=True)\neval('1')\n",
                encoding="utf-8")
            (p / "bad-plug.py").chmod(0o755)
            r = run("check_plugin.py", p)
            self.assertEqual(r.returncode, 1)
            self.assertIn("shell=True", r.stdout)
            self.assertIn("eval()", r.stdout)

    def test_name_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "my-plug"
            p.mkdir()
            (p / "other.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            self.assertEqual(run("check_plugin.py", p).returncode, 1)


if __name__ == "__main__":
    unittest.main()
