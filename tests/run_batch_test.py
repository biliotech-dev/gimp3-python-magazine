#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""GIMPのバッチモードで、GIMPの中で動くテストを1つ実行する（パソコン側で動かす）。

使い方:
    python3 tests/run_batch_test.py <GIMPの実行ファイル> <テストファイル> <プラグインのフォルダ>...

安全のための決まり
- 本物の設定フォルダを汚さないよう、使い捨ての一時フォルダを設定フォルダにする（GIMP3_DIRECTORY）。
- 外部コマンドは shell=False（リスト渡し）で呼ぶ。文字列をシェルに渡さない。
- テストファイルは、このリポジトリの中のものだけを受け付ける。
- 時間の上限をつける。
- 確認項目の数と合否は、短くする前の出力全部から決める。合否は GPM-TEST-OK と終了コードだけで決める。
  数えるのは gimp_testlib.check が出す「  ○ 」で始まる行だけ（プラグインが結果として出す「×」の行は数えない）。
- 時間切れ（1 回目 300 秒）のときは、止まる前に出ていた出力の最後を見せる。確認項目の失敗も Traceback も出ていなければ、
  新しい一時フォルダで、上限を 2 倍にして 1 回だけやり直す（機械が混んでいるとき、ふだん 20 秒のテストが 300 秒を超えた）。
  やり直しで合格したときは「不安定」と出し、終了コード 3（RETRIED_OK）で返す。グループのまとめにも「不安定」と出し、
  GitHub Actions では ::warning:: とジョブのまとめに書く（隠さない）。GPM_FLAKY_FAIL=1 なら、グループで不合格にする。
  時間切れのログは、落ちた理由の 1 行を先に出し、GIMP のいつものお知らせ（GLib-GIO-Message など）ははずす。
  失敗や Traceback が出ていた時間切れ・やり直しも時間切れ、は不合格。GPM_TIMEOUT_RETRY=0 なら、やり直さない。
- テストに要るもの（フォントなど）がなければ、テストは「GPM-TEST-SKIP: 理由」を出して止まる。そのときは
  「結果: 飛ばした」と出し、終了コード 4（SKIPPED）で返す（グループのまとめで別に数える）。
  環境変数 GPM_FAIL_ON_SKIP=1 のとき（CI）は、不合格にする。
- テストの頭に「# GPM-GIMPRC: (export-metadata-exif yes)」のような行があれば、その ( ) の中身だけを、
  使い捨ての設定フォルダの gimprc に書いてから GIMP を起こす（環境設定を決めた状態で確かめるため）。
  書けるのは GIMPRC_KEYS の名前と yes / no だけ。
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TIMEOUT_SEC = 300
OK_MARK = "GPM-TEST-OK"
CHECK_MARK = "  ○ "                # gimp_testlib.check が出す形（行の頭に空白 2 つ）
FAIL_MARK = "AssertionError: "     # check が通らなかったとき（1 回で止まる）
SKIP_MARK = "GPM-TEST-SKIP: "
SHOW_LINES = 80
GIMPRC_MARK = "# GPM-GIMPRC: "
GIMPRC_KEYS = {"export-metadata-exif", "export-metadata-xmp", "export-metadata-iptc",
               "export-comment", "export-thumbnail", "export-color-profile"}
RETRIED_OK = 3                     # 時間切れのあと、やり直しで合格＝不安定（グループのまとめで目立たせる）
SKIPPED = 4                        # 要るものがなくて飛ばした（グループのまとめで別に数える）


def count_checks(out: str):
    """出力全部から、通った確認項目の数と、通らなかった確認項目の数を数える。"""
    lines = out.splitlines()
    ok = sum(1 for l in lines if l.startswith(CHECK_MARK))
    ng = sum(1 for l in lines if l.startswith(FAIL_MARK))
    return ok, ng


def skip_reason(out: str):
    """飛ばした理由。check が通らなかったときは、飛ばしたことにしない。"""
    lines = out.splitlines()
    if any(l.startswith(FAIL_MARK) for l in lines):
        return None
    for l in lines:
        if l.startswith(SKIP_MARK):
            return l[len(SKIP_MARK):].strip()
    return None


def passed(returncode: int, out: str) -> bool:
    return returncode == 0 and any(l.strip() == OK_MARK for l in out.splitlines())


def run_gimp(cmd, env, timeout):
    """GIMP を動かす。時間切れのときは、GIMP が起こした子のプロセスもまとめて止める
    （AppImage の入口だけを止めると、GIMP が残って一時フォルダに書きつづけ、機械をさらに混ませる）。"""
    posix = os.name != "nt"
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         shell=False, start_new_session=posix)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if posix:
            import signal
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, shell=False)
            p.kill()
        out, err = p.communicate()
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err) from None
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def partial_text(e: subprocess.TimeoutExpired) -> str:
    parts = []
    for x in (e.stdout, e.stderr):
        if isinstance(x, bytes):
            x = x.decode("utf-8", "replace")
        parts.append(x or "")
    return "\n".join(parts)


def may_retry(partial: str) -> bool:
    """時間切れのとき、やり直してよいか。確認項目の失敗か Traceback が出ていたら、やり直さない（本当の失敗を隠さない）。"""
    if os.environ.get("GPM_TIMEOUT_RETRY", "1") == "0":
        return False
    return not any(l.startswith(FAIL_MARK) or l.startswith("Traceback") for l in partial.splitlines())


def inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO)
        return True
    except ValueError:
        return False


NOISE = ("GLib-GIO-Message", "dbind-WARNING", "Running without type2-runtime")


def tidy(text: str):
    """見せる行：空の行と、GIMP のいつものお知らせ（GLib-GIO-Message など）をはずす。"""
    return [l for l in text.splitlines() if l.strip() and not any(n in l for n in NOISE)]


def failure_reason(text: str) -> str:
    """止まる前の出力から、落ちた理由の 1 行（確認項目の失敗、Traceback のいちばん下の行）。なければ、ないと書く。"""
    lines = text.splitlines()
    for l in lines:
        if l.startswith(FAIL_MARK):
            return l.strip()
    if any(l.startswith("Traceback") for l in lines):
        tail = [l.strip() for l in lines if l.strip() and not l.startswith(" ") and "Error" in l]
        return tail[-1] if tail else "Traceback（理由の行は見つからない）"
    return "確認項目の失敗も Traceback も出ていない（止まりかけたか、機械が混んでいた）"


def report_timeout(label: str, sec: int, text: str) -> None:
    """時間切れのログ。落ちた理由を先に、GIMP のお知らせより前に出す。"""
    print(f"{label}時間切れで止めました（{sec} 秒）")
    print(f"    落ちた理由：{failure_reason(text)}")
    ok0, _ = count_checks(text)
    print(f"    そこまでに通った確認項目：{ok0}")
    marks = [l.strip() for l in text.splitlines() if l.startswith(CHECK_MARK) or (l[:1].strip() and "回目" in l[:12])]
    if marks:
        print(f"    最後に出た見出しか確認項目：{marks[-1]}")
    shown = tidy(text)[-10:]
    print("    止まる前の最後の出力（GIMP のいつものお知らせははずした）：")
    print("\n".join("        " + l for l in shown) if shown else "        （出力なし）")


def gimprc_lines(code: str):
    """テストの頭の「# GPM-GIMPRC: (名前 yes)」を読む。知らない名前や yes / no 以外は断る。"""
    out = []
    for line in code.splitlines():
        if not line.startswith(GIMPRC_MARK):
            continue
        body = line[len(GIMPRC_MARK):].strip()
        parts = body[1:-1].split() if body.startswith("(") and body.endswith(")") else []
        if len(parts) != 2 or parts[0] not in GIMPRC_KEYS or parts[1] not in ("yes", "no"):
            raise ValueError(f"GPM-GIMPRC の行が読めません: {body[:60]}")
        out.append(f"({parts[0]} {parts[1]})")
    return out


def attempt(gimp: Path, code: str, plugin_dirs, timeout: int):
    """毎回、新しい一時フォルダ（設定フォルダと出力）で GIMP を動かす。やり直しでも、1 回目の残りを使わない。"""
    with tempfile.TemporaryDirectory(prefix="gpm-test-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        # GIMP3_DIRECTORY で設定フォルダを丸ごと差しかえる（3つのOSで同じ方法。3.2.8/Linuxで確認）
        config = tmp / "gimp-config"
        plugins = config / "plug-ins"
        plugins.mkdir(parents=True)
        for d in plugin_dirs:
            dest = plugins / d.name
            shutil.copytree(d, dest)
            main_py = dest / (d.name + ".py")
            main_py.chmod(0o755)
        rc = gimprc_lines(code)
        if rc:
            (config / "gimprc").write_text("\n".join(rc) + "\n", encoding="utf-8")

        env = dict(os.environ)
        env["GIMP3_DIRECTORY"] = str(config)
        env["HOME"] = str(tmp)                      # Linux の念のため
        env["XDG_CONFIG_HOME"] = str(tmp / ".config")
        env["GPM_TEST_OUT"] = str(tmp / "out")
        env["GPM_REPO"] = str(REPO)                 # テストが部品と見本の画像を見つけるため
        (tmp / "out").mkdir()

        cmd = [str(gimp), "-i", "--batch-interpreter=python-fu-eval",
               "-b", code, "--quit"]
        res = run_gimp(cmd, env, timeout)           # 時間切れは TimeoutExpired のまま呼んだ側へ
        keep = os.environ.get("GPM_ARTIFACT_DIR")
        if keep:
            # 結果の画像を残したいときだけ、指定のフォルダへコピーする
            shutil.copytree(tmp / "out", Path(keep), dirs_exist_ok=True)
        return res


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    gimp = Path(argv[0])
    test_file = Path(argv[1])
    plugin_dirs = [Path(p) for p in argv[2:]]

    for p in [test_file, *plugin_dirs]:
        if not inside_repo(p):
            print(f"リポジトリの外のファイルは使いません: {p}")
            return 2
    if not gimp.is_file():
        print(f"GIMPが見つかりません: {gimp}")
        return 2

    code = test_file.read_text(encoding="utf-8")
    retried = False
    try:
        res = attempt(gimp, code, plugin_dirs, TIMEOUT_SEC)
    except subprocess.TimeoutExpired as e:
        partial = partial_text(e)
        report_timeout("", TIMEOUT_SEC, partial)
        if not may_retry(partial):
            why = ("GPM_TIMEOUT_RETRY=0 なので、やり直さない" if os.environ.get("GPM_TIMEOUT_RETRY", "1") == "0"
                   else "失敗か Traceback が出ていたので、やり直さない")
            print(f"結果: 不合格（時間切れ。{why}）")
            return 1
        print(f"新しい一時フォルダで、上限を {TIMEOUT_SEC * 2} 秒にして、1 回だけやり直します")
        retried = True
        try:
            res = attempt(gimp, code, plugin_dirs, TIMEOUT_SEC * 2)
        except subprocess.TimeoutExpired as e2:
            report_timeout("やり直しも", TIMEOUT_SEC * 2, partial_text(e2))
            print("結果: 不合格（2 回とも時間切れ）")
            return 1

    out = res.stdout + res.stderr
    print("\n".join(tidy(out)[-SHOW_LINES:]))
    ok, ng = count_checks(out)
    print(f"確認項目: ○ {ok} ／ × {ng}（出力全部から数えた）")
    if passed(res.returncode, out):
        if retried:
            print("結果: 不安定（1 回目は時間切れ、新しい一時フォルダでのやり直しで合格。機械が混んでいたか、止まりかけた可能性があります）")
            return RETRIED_OK
        print("結果: 合格")
        return 0
    if retried:
        print(f"    やり直しで落ちた理由：{failure_reason(out)}")
    reason = skip_reason(out)
    if reason is not None:
        if os.environ.get("GPM_FAIL_ON_SKIP") == "1":
            print(f"結果: 不合格（飛ばすことは許されていない：{reason}）")
            return 1
        print(f"結果: 飛ばした（{reason}）")
        return SKIPPED
    print(f"結果: 不合格（終了コード {res.returncode}）")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
