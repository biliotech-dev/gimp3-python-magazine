#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""GIMP 3 のPythonプラグインのフォルダを点検する（パソコン側で動かす）。

使い方:
    python3 check_plugin.py <プラグインのフォルダ>

調べること
1. フォルダ名と、中の .py ファイル名が同じか（GIMP 3 の決まり）
2. 1行目が「#!/usr/bin/env python3」か
3. 改行がWindows式（CRLF）になっていないか（環境によっては動かない原因）
4. 実行の許可が付いているか（macOS・Linux）
5. 危ない書き方がないか（eval・exec・pickle・shell=True・os.system など）

※ 5 は簡易な点検です。「見つからない＝安全」ではありません。
   ネットで拾ったプラグインは、これで点検したうえで、中身を読んで判断してください。
"""
import ast
import os
import sys
from pathlib import Path

DANGEROUS_CALLS = {
    "eval": "文字列をプログラムとして実行します",
    "exec": "文字列をプログラムとして実行します",
    "compile": "文字列をプログラムに変換します",
    "__import__": "名前を文字列で受け取って読み込みます",
    "os.system": "シェルを通して外部コマンドを実行します",
    "os.popen": "シェルを通して外部コマンドを実行します",
    "pickle.load": "中身を信用できないデータから、任意のプログラムが動く恐れがあります",
    "pickle.loads": "同上",
    "marshal.loads": "同上",
    "shelve.open": "内部でpickleを使います",
    "yaml.load": "安全な yaml.safe_load を使ってください",
    "tempfile.mktemp": "名前の横取りが起きます。NamedTemporaryFile か mkdtemp を使ってください",
}
NETWORK_MODULES = {"urllib.request", "http.client", "requests", "socket", "ftplib", "smtplib"}


def call_name(node):
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        return f"{f.value.id}.{f.attr}"
    return None


def scan(source, filename):
    findings = []
    tree = ast.parse(source, filename=filename)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node)
            if name in DANGEROUS_CALLS:
                findings.append((node.lineno, "危険", f"{name}()：{DANGEROUS_CALLS[name]}"))
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    findings.append((node.lineno, "危険", "shell=True：入力によっては別のコマンドが実行されます"))
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                if n in NETWORK_MODULES or n.split(".")[0] in {"requests", "socket"}:
                    findings.append((node.lineno, "確認", f"ネットにつなぐ部品 {n} を使っています。どこへ何を送るか確かめてください"))
                if n.split(".")[0] in {"subprocess"}:
                    findings.append((node.lineno, "確認", "外部コマンドを呼ぶ部品 subprocess を使っています。何を呼ぶか確かめてください"))
    return findings


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    folder = Path(argv[0])
    if not folder.is_dir():
        print(f"フォルダが見つかりません: {folder}")
        return 2
    problems = 0
    main_py = folder / (folder.name + ".py")
    if not main_py.is_file():
        print(f"× フォルダ名と同じ名前の {folder.name}.py がありません（GIMP 3 では必須）")
        return 1
    print(f"○ {main_py.name} があります")

    raw = main_py.read_bytes()
    if not raw.startswith(b"#!/usr/bin/env python3"):
        print("× 1行目が「#!/usr/bin/env python3」ではありません"); problems += 1
    else:
        print("○ 1行目（シバン）は正しいです")
    if b"\r\n" in raw:
        # GIMP 3.2.8（Linux AppImage）ではCRLFでも登録できた。ほかの環境のために、LFへそろえる
        print("△ 改行がWindows式（CRLF）です。環境によっては動かない原因になるので、LFにそろえてください")
    else:
        print("○ 改行はLFです")
    if os.name != "nt":
        if os.access(main_py, os.X_OK):
            print("○ 実行の許可が付いています")
        else:
            print(f"× 実行の許可がありません。chmod u+x \"{main_py}\" を実行してください"); problems += 1

    for py in sorted(folder.rglob("*.py")):
        try:
            source = py.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            print(f"× {py.name} がUTF-8で読めません"); problems += 1
            continue
        for line, level, msg in scan(source, str(py)):
            mark = "×" if level == "危険" else "△"
            print(f"{mark} {py.relative_to(folder)}:{line} {msg}")
            if level == "危険":
                problems += 1
    print("点検の結果:", "問題なし" if problems == 0 else f"{problems}件の問題")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
