# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-1〜5-5 の共通部品の単体テスト（GIMP なしで動く）。"""
import io
import json
import struct
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import ciplan, localapi, offsign, packkit, pkgplace  # noqa: E402


class Step05StartTests(unittest.TestCase):
    def test_refuse_real_model_even_when_env_set(self):
        old = os.environ.get("GPM_AI_ALLOW_REAL_CALLS")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            for mod in (packkit, localapi, pkgplace, ciplan, offsign):
                with self.assertRaises(ValueError):
                    mod.refuse_real_model(None)
        finally:
            if old is None:
                os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
            else:
                os.environ["GPM_AI_ALLOW_REAL_CALLS"] = old

    def test_packkit_zip_slip_and_gpl_refusal(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(packkit.naive_extract_unsafe(base, "../../evil.txt"), base / "../../evil.txt")
            with self.assertRaises(packkit.PackKitError):
                packkit.check_zip_member(base, "../../evil.txt")
            with self.assertRaises(packkit.PackKitError):
                packkit.check_zip_member(base, "/etc/passwd")
            with self.assertRaises(packkit.PackKitError):
                packkit.refuse_unsafe_license("GPL-3.0", "my-pack")
            with self.assertRaises(packkit.PackKitError):
                packkit.refuse_unsafe_license("CC0-1.0", "Photoshop公式パック")

            src = base / "src"
            src.mkdir()
            (src / "brush.gbr").write_bytes(b"GIMP-BRUSH-DATA")
            (src / "evil.py").write_text("print(1)\n", encoding="utf-8")
            rows = packkit.scan_assets(src, "calm-pack", "CC0-1.0", "biliotech")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["arc_name"], "calm-pack/brush.gbr")
            zp = base / "out.zip"
            packkit.write_zip_bytes(zp, rows, packkit.build_notice_text(rows))
            self.assertIn("calm-pack/brush.gbr", packkit.inspect_zip_bytes(zp, base / "unpack"))

            bad_zp = base / "bad.zip"
            with zipfile.ZipFile(bad_zp, "w") as zf:
                zf.writestr("../escape.txt", b"x")
            with self.assertRaises(packkit.PackKitError):
                packkit.inspect_zip_bytes(bad_zp, base / "unpack")

            # 申告サイズを小さくしても、実際の展開サイズで上限を見る
            spoof = base / "spoof.zip"
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("big.bin", b"\0" * (packkit.MAX_UNPACK_BYTES + 1024))
            data = bytearray(buf.getvalue())
            i = data.find(b"PK\x01\x02")
            struct.pack_into("<I", data, i + 24, 10)
            j = data.find(b"PK\x03\x04")
            struct.pack_into("<I", data, j + 22, 10)
            spoof.write_bytes(bytes(data))
            with self.assertRaises(packkit.PackKitError):
                packkit.inspect_zip_bytes(spoof, base / "unpack")

            many = base / "many.zip"
            with zipfile.ZipFile(many, "w") as zf:
                for n in range(packkit.MAX_ZIP_MEMBERS + 1):
                    zf.writestr(f"f{n}.txt", b"x")
            with self.assertRaises(packkit.PackKitError):
                packkit.inspect_zip_bytes(many, base / "unpack")

    def test_localapi_host_and_secret_guard(self):
        self.assertEqual(localapi.naive_bind_all(), "0.0.0.0:8765")
        with self.assertRaises(localapi.LocalApiError):
            localapi.refuse_start_daemon()
        with self.assertRaises(localapi.LocalApiError):
            localapi.validate_spec({"bind_host": "0.0.0.0", "action": "resize_preview"})
        with self.assertRaises(localapi.LocalApiError):
            localapi.validate_spec({"bind_host": "127.0.0.1", "action": "resize_preview", "api_key": "dummy"})
        ok = localapi.validate_spec({"bind_host": "127.0.0.1", "port": 8765, "action": "resize_preview", "max_items": 4})
        self.assertEqual(ok["bind_host"], "127.0.0.1")
        self.assertIn("127.0.0.1:8765", localapi.build_plan_text(ok))
        with self.assertRaises(localapi.LocalApiError):
            localapi.validate_spec({"bind_host": "localhost", "action": "resize_preview"})
        with self.assertRaises(localapi.LocalApiError):
            localapi.validate_spec({"bind_host": "127.0.0.1", "port": "abc", "action": "resize_preview"})
        with self.assertRaises(localapi.LocalApiError):
            localapi.validate_spec({"bind_host": "127.0.0.1", "action": "resize_preview", "max_items": "x"})

    def test_pkgplace_least_privilege_and_symlink(self):
        self.assertIn("--filesystem=home", pkgplace.naive_broad_permission("linux-flatpak"))
        with self.assertRaises(pkgplace.PkgPlaceError):
            pkgplace.refuse_system_install()
        with tempfile.TemporaryDirectory() as d:
            pdir = Path(d) / "my-plug"
            pdir.mkdir()
            (pdir / "my-plug.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            plan = pkgplace.inspect_plugin_dir(pdir, "linux-flatpak")
            self.assertIn("org.gimp.GIMP", plan["dest_preview"])
            self.assertIn("--filesystem=home は付けない", plan["perm"])
        for kind, info in pkgplace.TARGETS.items():
            self.assertIn("3.2", info["dest"], kind)
            self.assertNotIn("3.0", info["dest"], kind)

    def test_ciplan_sha_pin_and_permissions(self):
        self.assertIn("@v4", ciplan.naive_unpinned_uses("actions/checkout@v4"))
        with self.assertRaises(ciplan.CiPlanError):
            ciplan.refuse_remote_ci()
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.yml"
            bad.write_text("permissions:\n  contents: read\nsteps:\n  - uses: actions/checkout@v4\n", encoding="utf-8")
            with self.assertRaises(ciplan.CiPlanError):
                ciplan.inspect_workflow(bad)
            good = Path(d) / "good.yml"
            sha = "a" * 40
            good.write_text(
                f"permissions:\n  contents: read\nenv:\n  PYTHONUTF8: '1'\nmatrix:\n  os: [ubuntu-latest, windows-latest, macos-latest]\nsteps:\n  - uses: actions/checkout@{sha}\n",
                encoding="utf-8",
            )
            info = ciplan.inspect_workflow(good)
            self.assertEqual(info["uses_count"], 1)
            self.assertEqual(len(info["os_found"]), 3)

    def test_offsign_hmac_and_private_key_guard(self):
        self.assertTrue(offsign.naive_plain_compare("abc", "abc"))
        with self.assertRaises(offsign.OffSignError):
            offsign.refuse_online_check()
        payload = {"holder": "yamada", "edition": "sample-pack"}
        sig = offsign.sign_sample_hmac(payload, "check-phrase-1")
        self.assertTrue(offsign.verify_sample_hmac(payload, "check-phrase-1", sig))
        self.assertFalse(offsign.verify_sample_hmac({"holder": "other", "edition": "sample-pack"}, "check-phrase-1", sig))
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.json"
            bad.write_text(json.dumps({"holder": "a", "edition": "b", "sig": "0", "private_key": "x"}), encoding="utf-8")
            with self.assertRaises(offsign.OffSignError):
                offsign.load_license_file(bad)


if __name__ == "__main__":
    unittest.main()
