#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-27：ひな形で作ったプラグインを、本当に GIMP に読みこませて、作ったテストを動かす（パソコン側で動かす）。

GIMP はプラグインを起動のときに読むので、gpm-scaffold のテスト（GIMP の中）では確かめられない。
ここでは gpm_core.scaffold で作ったフォルダを、リポジトリの中の一時フォルダに置き、run_batch_test.py で動かす。
使い方: python3 tests/step02/scaffold_e2e.py <GIMPの実行ファイル>
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "core"))
from gpm_core import scaffold  # noqa: E402

TMP = REPO / "tests" / "step02" / "_scaffold_e2e_tmp"


def run_test(gimp, project, pid):
    r = subprocess.run([sys.executable, str(REPO / "tests" / "run_batch_test.py"), gimp,
                        str(project / "tests" / f"test_{pid}.py"), str(project / pid)],
                       capture_output=True, text=True, timeout=1000, shell=False)   # 時間切れのやり直し（300＋600 秒）より長く
    return r.returncode, r.stdout + r.stderr


def show(out, keys):
    """決まった言葉のある行だけを出す。プロセスの番号と時刻は、毎回変わるので消す。"""
    for line in out.splitlines():
        if any(k in line for k in keys):
            line = re.sub(r"^\(\S+:\d+\): ", "", line.strip())
            print("   ", re.sub(r" \d\d:\d\d:\d\d\.\d+: ", " ", line))


def main(argv):
    gimp = argv[0]
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir()
    ok = True
    try:
        print("1：ひな形で作ったプラグインを GIMP に読みこませる")
        spec = scaffold.make_spec("frame-maker", 'Add "Frame"...', kind="layer", submenu="My Tools",
                                  label_ja="フレームを足す...")
        project = scaffold.write_project(TMP, spec, scaffold.plan(spec))
        chk = subprocess.run([sys.executable, str(REPO / "code/step00/tools/check_plugin.py"), str(project / spec.plugin_id)],
                             capture_output=True, text=True, timeout=60, shell=False)
        print("    点検ツール：", chk.stdout.strip().splitlines()[-1])
        code, out = run_test(gimp, project, spec.plugin_id)
        show(out, ["  ○", "確認項目", "結果:", "catalog", "Localization"])
        ok &= code in (0, 3) and "Localization disabled" not in out     # 3：時間切れのあと、やり直しで合格

        print("2（失敗1）：名前を「My_Tool」のまま使う")
        bad = scaffold.Spec(scaffold.id_naive(" My_Tool "), "My Tool...")
        project = TMP / "My_Tool-project"
        for rel, data in [(f"{bad.plugin_id}/{bad.plugin_id}.py", scaffold.render_plugin(bad).encode()),
                          (f"tests/test_{bad.plugin_id}.py", scaffold.render_test(bad).encode())]:
            (project / rel).parent.mkdir(parents=True, exist_ok=True)
            (project / rel).write_bytes(data)
        code, out = run_test(gimp, project, bad.plugin_id)
        show(out, ["canonical", "failed to create", "AssertionError:", "結果:"])
        ok &= code != 0 and "gimp_is_canonical_identifier" in out
        try:
            scaffold.check_id(bad.plugin_id)
        except scaffold.ScaffoldError as e:
            print("    このツールは：", e)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print("GPM-TEST-OK" if ok else "GPM-TEST-NG")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
