#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""tests/gimp_tests.txt のうち、決めたグループのテストを、GIMP のバッチモードで順に動かす。

使い方：
    python tests/run_gimp_group.py GIMPの実行ファイル --group 2      # グループ 2 だけ
    python tests/run_gimp_group.py GIMPの実行ファイル --group all    # 全部

- 1 本が不合格でも、残りを最後まで動かし、最後にまとめて不合格（終了コード 1）にする。
- 1 本ごとにかかった秒数を出す（グループの分け直しに使う）。
- 時間切れのあとやり直しで合格したテストは「不安定」と数える。GitHub Actions では ::warning:: を出し、
  ジョブのまとめ（GITHUB_STEP_SUMMARY）にも書く。GPM_FLAKY_FAIL=1 なら、不安定も不合格にする。
- 要るものがなくて飛ばしたテストは「飛ばした」と別に数える。
- 外部コマンドは、この Python と GIMP だけ。shell は使わない。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIST = REPO / "tests" / "gimp_tests.txt"
KINDS = ("batch", "e2e")


def load(path: Path = LIST):
    """一覧を読む。[(グループ, 種類, テスト, プラグイン)]。形が違う行はエラーにする。"""
    items = []
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) not in (3, 4) or not parts[0].isdigit() or parts[1] not in KINDS:
            raise ValueError(f"{path.name} の {n} 行目の形が違います：{raw}")
        group, kind, test = int(parts[0]), parts[1], parts[2]
        plugin = parts[3] if len(parts) == 4 else ""
        if (kind == "batch") != bool(plugin):
            raise ValueError(f"{path.name} の {n} 行目：batch にはプラグインのフォルダが要り、e2e には要りません")
        for p in (test, plugin):
            if p and (p.startswith("/") or ".." in Path(p).parts):
                raise ValueError(f"{path.name} の {n} 行目：リポジトリの中の相対パスだけにしてください：{p}")
        items.append((group, kind, test, plugin))
    return items


RETRIED_OK = 3          # run_batch_test.py：時間切れのあと、やり直しで合格（不安定）
SKIPPED = 4             # run_batch_test.py：要るものがなくて飛ばした


def summary_mark(code: int) -> str:
    if code == 0:
        return "合格"
    if code == RETRIED_OK:
        return "不安定（時間切れのあと、やり直しで合格）"
    if code == SKIPPED:
        return "飛ばした"
    return f"不合格（終了コード {code}）"


def flaky_notice(test: str):
    """不安定なテストを CI の画面で目立たせる（GitHub Actions のときだけ）。"""
    if "GITHUB_ACTIONS" not in os.environ:
        return
    print(f"::warning title=不安定なテスト::{test} は時間切れのあと、やり直しで合格しました。続くなら調べてください", flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"- ⚠ 不安定：{test}（時間切れのあと、やり直しで合格）\n")


def summary_line(group: str, n: int, failed, flaky, skipped, sec: float) -> str:
    extra = "".join(f"、{k} {len(v)} 本" for k, v in (("不安定", flaky), ("飛ばした", skipped)) if v)
    return f"グループ {group}：{n} 本、不合格 {len(failed)} 本{extra}、{sec:.0f} 秒"


def command(gimp: str, kind: str, test: str, plugin: str):
    if kind == "batch":
        return [sys.executable, str(REPO / "tests" / "run_batch_test.py"), gimp, test, plugin]
    return [sys.executable, str(REPO / test), gimp]


def snapshot():
    """不合格のすぐあとに、時刻・起動からの時間・メモリ・動いているプロセス（多い順 25）を残す。
    外から TERM が届いた形（Terminated・gimp_wire_read の EOF）で落ちたとき、同じ時刻に何が動いていたかを見るため。"""
    print("  不合格の直後の様子：", time.strftime("%Y-%m-%d %H:%M:%S %Z"), flush=True)
    for cmd in (["uptime"], ["free", "-m"], ["ps", "-eo", "pid,ppid,etimes,rss,args", "--sort=-rss"]):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            continue
        for line in out[:26]:
            print("    " + line[:200], flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gimp")
    ap.add_argument("--group", default="all")
    a = ap.parse_args(argv)
    items = load()
    if a.group != "all":
        if not a.group.isdigit():
            print("--group は番号か all です")
            return 2
        items = [it for it in items if it[0] == int(a.group)]
    if not items:
        print(f"グループ {a.group} のテストはありません")
        return 2
    failed, retried, skipped, start = [], [], [], time.monotonic()
    strict = os.environ.get("GPM_FLAKY_FAIL") == "1"
    for group, kind, test, plugin in items:
        t0 = time.monotonic()
        print(f"::group::{test}" if "GITHUB_ACTIONS" in os.environ else f"== {test}", flush=True)
        r = subprocess.run(command(a.gimp, kind, test, plugin), cwd=REPO)
        sec = time.monotonic() - t0
        if "GITHUB_ACTIONS" in os.environ:
            print("::endgroup::")
        mark = summary_mark(r.returncode)
        print(f"時間: {test} {sec:.0f} 秒 {mark}", flush=True)
        if r.returncode == RETRIED_OK:
            retried.append(test)
            flaky_notice(test)
            if strict:
                failed.append(test)
        elif r.returncode == SKIPPED:
            skipped.append(test)
        elif r.returncode != 0:
            failed.append(test)
            snapshot()
    line = summary_line(a.group, len(items), failed, retried, skipped, time.monotonic() - start)
    print(line)
    for t in failed:
        print("  不合格：", t)
    for t in retried:
        print("  不安定（時間切れのあと、やり直しで合格。混んでいたか、止まりかけた。続くなら調べる）：", t)
    for t in skipped:
        print("  飛ばした：", t)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path and "GITHUB_ACTIONS" in os.environ:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
