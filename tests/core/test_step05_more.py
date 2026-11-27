# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-6〜5-9 の共通部品の単体テスト（GIMP なしで動く。ネットにはつながない）。"""
import ast
import json
import os
import sys
import tempfile
import unittest
import zipfile
import io
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))

from gpm_core import diaginfo, gexpack, i18nkit, updcheck  # noqa: E402

CORE = Path(__file__).resolve().parents[2] / "core" / "gpm_core"
NET_MODULES = {"socket", "http", "urllib", "requests", "ftplib", "smtplib", "ssl", "subprocess", "asyncio"}


def releases(repo="biliotech/gpm-sample"):
    base = f"https://github.com/{repo}/releases/tag/"
    return [
        {"tag_name": "v0.9.0", "draft": False, "prerelease": False, "html_url": base + "v0.9.0", "assets": [{"name": "a.zip"}]},
        {"tag_name": "v0.10.0", "draft": False, "prerelease": False, "html_url": base + "v0.10.0",
         "assets": [{"name": "gpm-sample-0.10.0.zip"}, {"name": "SHA256SUMS.txt"}]},
        {"tag_name": "v0.11.0", "draft": False, "prerelease": True, "html_url": base + "v0.11.0", "assets": []},
        {"tag_name": "v1.0.0", "draft": True, "prerelease": False, "html_url": base + "v1.0.0", "assets": []},
    ]


class Step05MoreTests(unittest.TestCase):
    def test_refuse_real_model_even_when_env_set(self):
        old = os.environ.get("GPM_AI_ALLOW_REAL_CALLS")
        os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
        try:
            for mod in (updcheck, i18nkit, diaginfo, gexpack):
                with self.assertRaises(ValueError):
                    mod.refuse_real_model(None)
        finally:
            if old is None:
                os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
            else:
                os.environ["GPM_AI_ALLOW_REAL_CALLS"] = old

    def test_no_network_imports(self):
        for name in ("updcheck", "i18nkit", "diaginfo", "gexpack"):
            tree = ast.parse((CORE / f"{name}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    mods = [node.module]
                for m in mods:
                    self.assertNotIn(m.split(".")[0], NET_MODULES, f"{name}: {m}")

    def test_updcheck_saved_json(self):
        self.assertFalse(updcheck.naive_string_newer("0.9.0", "0.10.0"))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "releases.json"
            p.write_text(json.dumps(releases()), encoding="utf-8")
            data = updcheck.load_releases_file(p)
            latest = updcheck.pick_latest(data, "biliotech/gpm-sample")
            res = updcheck.compare("0.9.0", latest)
            self.assertTrue(res["newer"])
            self.assertEqual(res["latest"], "0.10.0")
            self.assertTrue(res["has_sums"])
            self.assertEqual(res["skipped"], 2)
            self.assertFalse(updcheck.compare("v0.10.0", latest)["newer"])
            with self.assertRaises(ValueError):
                updcheck.pick_latest(data, "someone/other")
            bad = releases()
            bad[1]["html_url"] = "https://evil.example/biliotech/gpm-sample/releases/tag/v0.10.0"
            with self.assertRaises(ValueError):
                updcheck.pick_latest(bad, "biliotech/gpm-sample")
            link = Path(d) / "link.json"
            link.symlink_to(p)
            with self.assertRaises(ValueError):
                updcheck.load_releases_file(link)
            big = Path(d) / "big.json"
            big.write_text("[" + ",".join(["{}"] * 51) + "]", encoding="utf-8")
            with self.assertRaises(ValueError):
                updcheck.load_releases_file(big)
        with self.assertRaises(ValueError):
            updcheck.refuse_auto_update()
        with self.assertRaises(ValueError):
            updcheck.parse_version("1.2")

    def test_i18nkit_ast_only(self):
        src = 'import sys\nraise SystemExit("実行されたら困る")\n_("開く")\n# _("古い文言")\n_(\'保存する\')\nn=1\n_(f"{n} 枚")\n_("開く")\n_("改行\\nと\\"引用\\"")\n'
        self.assertIn("古い文言", i18nkit.naive_regex_extract(src))
        self.assertNotIn("保存する", i18nkit.naive_regex_extract(src))
        res = i18nkit.extract_messages("p.py", src)
        msgs = [m for m, _ in res["messages"]]
        self.assertEqual(msgs, ["開く", "保存する", '改行\nと"引用"'])
        self.assertEqual(res["skipped"], [7])
        pot = i18nkit.build_pot_text(res, "ja")
        self.assertIn('#: p.py:3 p.py:8', pot)
        self.assertIn('msgid "改行\\nと\\"引用\\""', pot)
        self.assertIn('"Language: ja\\n"', pot)
        with self.assertRaises(ValueError):
            i18nkit.build_pot_text(res, "ja;rm")
        with self.assertRaises(ValueError):
            i18nkit.extract_messages("p.py", '_("見えない\u202e文字")\n')
        with self.assertRaises(ValueError):
            i18nkit.refuse_import_plugin()

    def test_diaginfo_hides_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            home = str(Path(d) / "home" / "taro")
            plug = Path(home) / "plug-ins" / "sample-plug"
            plug.mkdir(parents=True)
            (plug / "sample-plug.py").write_text("print(1)\n", encoding="utf-8")
            (plug / "gpm_core").mkdir()
            env = {"LANG": "ja_JP.UTF-8", "XDG_CONFIG_HOME": home + "/.config", "MY_API_TOKEN": "TESTTOKEN-abcdef123456",
                   "GPM_AI_ALLOW_REAL_CALLS": "1", "PATH": "/usr/bin"}
            self.assertEqual(diaginfo.count_secret_like(diaginfo.naive_dump_env(env)), 1)
            info = diaginfo.collect(plug, "3.2.8", env, home=home, user="taro")
            rep = diaginfo.build_report_text(info)
            self.assertNotIn("TESTTOKEN", rep)
            self.assertNotIn("MY_API_TOKEN", rep)
            self.assertNotIn("taro", rep)
            self.assertIn("~/.config", rep)
            self.assertIn("ほかの環境変数 2 件", rep)
            self.assertIn("sample-plug.py", rep)
            self.assertIn("gpm_core", rep)
            # ホームの大文字小文字・末尾の区切り、途中に同じ文字列があるパス
            self.assertEqual(diaginfo.mask_path(r"c:\users\hanako\AppData", r"C:\Users\Hanako", "Hanako"),
                             r"~\AppData")
            self.assertEqual(diaginfo.mask_path("/home/bob/x", "/home/bob/", "bob"), "~/x")
            self.assertEqual(diaginfo.mask_path("/var/home/hanako/x", "/home/hanako", "hanako"),
                             "/var/home/<user>/x")
            self.assertEqual(diaginfo.mask_path("/Users/HANAKO_Y/Library", "/Users/hanako_y", "hanako_y"),
                             "~/Library")
            (plug / "link.py").symlink_to(plug / "sample-plug.py")
            with self.assertRaises(ValueError):
                diaginfo.collect(plug, "3.2.8", env, home=home, user="taro")
            with self.assertRaises(ValueError):
                diaginfo.collect(plug, "3.2.8; rm", env, home=home, user="taro")
        with self.assertRaises(ValueError):
            diaginfo.refuse_auto_send()

    def test_gexpack_structure(self):
        meta = gexpack.check_fields("org.example.sample-plug", "見本 <&> プラグイン", "説明", "1.0.0", "2026-11-25", "MIT")
        xml = gexpack.build_metainfo(meta, "sample-plug.py")
        self.assertIn("見本 &lt;&amp;&gt; プラグイン", xml)
        self.assertIn('<value key="GIMP::plug-in-path">sample-plug.py</value>', xml)
        self.assertIn("<extends>org.gimp.GIMP</extends>", xml)
        self.assertIn("</name><x>", gexpack.naive_metainfo("a.b.c", "</name><x>"))
        with tempfile.TemporaryDirectory() as d:
            plug = Path(d) / "sample-plug"
            (plug / "gpm_core" / "__pycache__").mkdir(parents=True)
            (plug / "sample-plug.py").write_text("print(1)\n", encoding="utf-8")
            (plug / "gpm_core" / "x.py").write_text("y=1\n", encoding="utf-8")
            (plug / "gpm_core" / "__pycache__" / "x.cpython-313.pyc").write_bytes(b"\0")
            col = gexpack.collect_plugin(plug)
            self.assertEqual(col["skipped"], 1)
            built = gexpack.build_gex_bytes(meta, col)
            with zipfile.ZipFile(io.BytesIO(built["data"])) as zf:
                names = zf.namelist()
                self.assertEqual(names[0], "org.example.sample-plug/org.example.sample-plug.metainfo.xml")
                self.assertIn("org.example.sample-plug/sample-plug.py", names)
                self.assertIn("org.example.sample-plug/gpm_core/x.py", names)
                self.assertFalse(any("__pycache__" in n for n in names))
                mode = zf.getinfo("org.example.sample-plug/sample-plug.py").external_attr >> 16
                self.assertEqual(mode & 0o777, 0o755)
            (plug / "run.sh").write_text("echo\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                gexpack.collect_plugin(plug)
        for bad in (("Org.Example", "n", "s", "1.0.0", "2026-11-25", "MIT"),
                    ("org.example.p", "n", "s", "1.0", "2026-11-25", "MIT"),
                    ("org.example.p", "n", "s", "1.0.0", "2026-11-25", "WTFPL")):
            with self.assertRaises(ValueError):
                gexpack.check_fields(*bad)
        with self.assertRaises(ValueError):
            gexpack.refuse_auto_install()


if __name__ == "__main__":
    unittest.main()
