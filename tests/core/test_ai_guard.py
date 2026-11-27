# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
import os
import unittest
from unittest import mock

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2] / "core"))  # PYTHONPATH なしで動くように

from gpm_core import ai_guard as A
from gpm_core import safety


class BudgetTests(unittest.TestCase):
    def test_default_is_no_real_calls(self):
        b = A.Budget.from_env({})
        self.assertFalse(b.real_allowed)
        self.assertEqual((b.max_calls, b.max_output_tokens, b.timeout_sec), (1, 512, 30))

    def test_only_exact_1_opens(self):
        for v in ("true", "yes", "on", "01", " 1", "1 ", "TRUE", ""):
            self.assertFalse(A.Budget.from_env({A.ENV_ALLOW: v}).real_allowed, v)
        self.assertTrue(A.Budget.from_env({A.ENV_ALLOW: "1"}).real_allowed)

    def test_hard_caps(self):
        b = A.Budget.from_env({A.ENV_MAX_CALLS: "1000", A.ENV_MAX_OUTPUT: "999999", A.ENV_TIMEOUT: "3600"})
        self.assertEqual((b.max_calls, b.max_output_tokens, b.timeout_sec), (2, 2048, 60))
        for bad in ("0", "-1", "1.5", "abc", "1e3"):
            with self.assertRaises(A.AiGuardError):
                A.Budget.from_env({A.ENV_MAX_CALLS: bad})


class GuardTests(unittest.TestCase):
    def test_real_provider_needs_opt_in(self):
        def real(prompt, **kw):  # 本物の代わり。呼ばれたら失敗にする
            raise AssertionError("呼ばれてはいけない")
        with self.assertRaises(A.RealCallsNotAllowed):
            A.Guard(real, A.Budget.from_env({}))
        with self.assertRaises(A.RealCallsNotAllowed):
            A.Guard(real, A.Budget.from_env({A.ENV_ALLOW: "true"}))

    def test_fake_ok_and_caps_passed(self):
        fake = A.FakeProvider(reply="abc")
        g = A.Guard(fake, A.Budget.from_env({}))
        self.assertEqual(g.call("hello"), "abc")
        self.assertEqual(fake.calls[0]["max_output_tokens"], 512)
        self.assertEqual(fake.calls[0]["timeout_sec"], 30)
        with self.assertRaises(A.BudgetExceeded):
            g.call("again")
        self.assertEqual(len(fake.calls), 1)

    def test_stop_on_first_error_no_retry(self):
        fake = A.FakeProvider(fail_on=1)
        g = A.Guard(fake, A.Budget.from_env({A.ENV_MAX_CALLS: "2"}))
        with self.assertRaises(A.GuardStopped):
            g.call("x")
        with self.assertRaises(A.GuardStopped):
            g.call("y")
        self.assertEqual(len(fake.calls), 1)

    def test_input_limits(self):
        g = A.Guard(A.FakeProvider(), A.Budget.from_env({}))
        with self.assertRaises(A.BudgetExceeded):
            g.call("あ" * 8001)
        with self.assertRaises(A.AiGuardError):
            g.call("  ")

    def test_never_reads_keys(self):
        env = {"OPENAI_API_KEY": "sk-test-not-real", "GEMINI_API_KEY": "x", A.ENV_ALLOW: "0"}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(safety, "get_secret", side_effect=AssertionError("キーを読んではいけない")):
            g = A.Guard(A.FakeProvider(), A.Budget.from_env(os.environ))
            g.call("hello")
        self.assertIn("呼ばない", A.Budget.from_env({}).describe())


if __name__ == "__main__":
    unittest.main()
