#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""core/gpm_core を、各プラグインのフォルダへコピー（同梱）する。

GIMP のプラグインは、自分のフォルダの中のものだけを使う決まりにしている。
外の場所を sys.path に足すと、同じ名前の別のファイルを読まされる恐れがあるため。

使い方:
    python3 scripts/vendor_core.py          # コピーする
    python3 scripts/vendor_core.py --check  # コピーが最新かだけを調べる（CI 用）
"""
import filecmp
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CORE = REPO / "core" / "gpm_core"


def plugin_dirs():
    """共通部品（gpm_core）を import しているプラグインのフォルダ。"""
    for d in sorted((REPO / "code").glob("step*/*")):
        main_py = d / (d.name + ".py")
        if main_py.is_file() and "from gpm_core" in main_py.read_text(encoding="utf-8"):
            yield d


def core_files():
    return sorted(p for p in CORE.glob("*.py"))


def main(argv):
    check = "--check" in argv
    bad = []
    for d in plugin_dirs():
        dest = d / "gpm_core"
        if check:
            for f in core_files():
                t = dest / f.name
                if not t.is_file() or not filecmp.cmp(f, t, shallow=False):
                    bad.append(str(t.relative_to(REPO)))
            extra = {p.name for p in dest.glob("*.py")} - {f.name for f in core_files()}
            bad += [str((dest / e).relative_to(REPO)) for e in extra]
            continue
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir()
        for f in core_files():
            shutil.copyfile(f, dest / f.name)   # 実行の許可はつけない
        print("コピーしました:", dest.relative_to(REPO))
    if check:
        if bad:
            print("最新でない同梱ファイル:", *bad, sep="\n  ")
            return 1
        print("同梱の共通部品は最新です")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
