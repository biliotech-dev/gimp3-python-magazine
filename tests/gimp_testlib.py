# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""GIMP の中で動くテストの共通部分。run_batch_test.py から動かしたときだけ使える。"""
import hashlib
import os
import shutil
import sys
from pathlib import Path

REPO = Path(os.environ["GPM_REPO"])
OUT = Path(os.environ["GPM_TEST_OUT"])
FIXTURES = REPO / "tests" / "fixtures"
sys.path.insert(0, str(REPO / "core"))   # テストのときだけ。プラグインは同梱の部品を使う

from gi.repository import Gimp, Gio  # noqa: E402

try:                                     # 1 行ずつ出す。時間切れで止めたとき、どこまで進んだかがログに残る
    sys.stdout.reconfigure(line_buffering=True)
except (AttributeError, ValueError):
    pass


def fresh_dirs(name, fixtures=()):
    """OUT/<name>/in と out を作り、見本の画像を in にコピーする。"""
    base = OUT / name
    src, dst = base / "in", base / "out"
    src.mkdir(parents=True)
    dst.mkdir(parents=True)
    for f in fixtures:
        shutil.copy2(FIXTURES / f, src / Path(f).name)
    return src, dst


def digest_dir(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(folder).iterdir()) if p.is_file() and not p.is_symlink()}


def run_proc(name, **props):
    proc = Gimp.get_pdb().lookup_procedure(name)
    assert proc is not None, f"{name} が登録されていません"
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        k = k.replace("_", "-")
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k, v)
    result = proc.run(cfg)
    return result.index(0)


def load(path):
    return Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(path)))


def read_report(path):
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


class Skip(Exception):
    """テストに要るもの（フォントなど）がないとき。run_batch_test.py が「飛ばした」と出す。"""


def skip(reason):
    print("GPM-TEST-SKIP:", reason)
    raise Skip(reason)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ○", msg)
