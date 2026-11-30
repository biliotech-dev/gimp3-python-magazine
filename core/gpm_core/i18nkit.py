# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-7：プラグインの .py から翻訳する文言を取り出し、翻訳のひな形（.pot / .po）を作る（プラグインを実行しない。機械翻訳もしない。GIMP なしで動く）。"""
from __future__ import annotations

import ast
import os
import re
import stat
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import text
from . import selectai as S

MAX_PY_BYTES = 256_000
MAX_MSGS = 500
MAX_MSG_LEN = 500
FUNC_NAMES = ("_", "gettext", "N_")
LANG_RE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")
NOTE = ("結果は目安です。このツールはプラグインを実行せず、機械翻訳もしません。"
        "訳は人が入れ、できあがった .po は翻訳した人と一緒に読み直してください")


class I18nKitError(ValueError):
    pass


def refuse_real_model(path: Optional[str] = None) -> None:
    """AI の翻訳モデルや外部の翻訳 API はこのツールでは呼ばない。"""
    S.refuse_real_model(path)


def naive_regex_extract(source: str) -> List[str]:
    """失敗の見本：正規表現で _("...") を拾う（コメントの中も拾い、' で囲んだ文言は落とす）。"""
    return re.findall(r'_\("(.*?)"\)', source)


def refuse_import_plugin() -> None:
    raise I18nKitError("文言を集めるためにプラグインを import したり実行したりはしません。.py を文字として読み、構文だけを調べます")


def read_source(py_path) -> Tuple[str, str]:
    if py_path is None or str(py_path).strip() == "":
        raise I18nKitError("文言を取り出す .py ファイルを選んでください")
    p = Path(py_path)
    if p.suffix.lower() != ".py":
        raise I18nKitError(".py のファイルを選んでください")
    if p.is_symlink() or not p.is_file():
        raise I18nKitError(".py は、リンクではない、ふつうのファイルを選んでください")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(p, flags)
    except OSError as e:
        raise I18nKitError("リンクまたは開けないファイルは読みません") from e
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_PY_BYTES:
            raise I18nKitError(f"ファイルが大きすぎます（{MAX_PY_BYTES // 1000}KB まで）")
        raw = f.read(MAX_PY_BYTES + 1)
    if len(raw) > MAX_PY_BYTES:
        raise I18nKitError(f"ファイルが大きすぎます（{MAX_PY_BYTES // 1000}KB まで）")
    try:
        return p.name, raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise I18nKitError("UTF-8 で書かれた .py を選んでください") from e


def extract_messages(name: str, source: str) -> Dict[str, object]:
    """構文木（ast）だけを使って、_("文字") の形の文言を取り出す。実行はしない。"""
    try:
        tree = ast.parse(source, filename=name)
    except SyntaxError as e:
        raise I18nKitError(f"構文の誤りがある .py は読みません（{e.lineno} 行目）") from e
    found: Dict[str, List[int]] = {}
    skipped: List[int] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNC_NAMES):
            continue
        if len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            msg = node.args[0].value
            if not msg:
                continue
            text.check_user_text(f"{node.lineno} 行目の文言", msg, MAX_MSG_LEN, allow_newline=True)
            found.setdefault(msg, []).append(node.lineno)
        else:
            skipped.append(node.lineno)
    if not found:
        raise I18nKitError("_(\"…\") の形の文言が見つかりません")
    if len(found) > MAX_MSGS:
        raise I18nKitError(f"文言は {MAX_MSGS} 件までにしてください")
    msgs = sorted(found.items(), key=lambda kv: min(kv[1]))
    return {"file": name, "messages": msgs, "skipped": sorted(skipped)}


def _po_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\n", "\\n")


def check_lang(lang: str) -> str:
    if not LANG_RE.match(lang or ""):
        raise I18nKitError("言語コードは ja・en・pt_BR のような形で入れてください")
    return lang


def build_pot_text(res: Dict[str, object], lang: str = "") -> str:
    """翻訳のひな形を作る。作者のメールや氏名は入れない（必要なら人が足す）。"""
    head = [
        "# 翻訳のひな形（GPM i18nkit で作成。訳は人が入れる）",
        'msgid ""',
        'msgstr ""',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
    ]
    if lang:
        head.append(f'"Language: {check_lang(lang)}\\n"')
    out = head + [""]
    for msg, lines in res["messages"]:
        refs = " ".join(f"{res['file']}:{n}" for n in sorted(set(lines)))
        out += [f"#: {refs}", f'msgid "{_po_escape(msg)}"', 'msgstr ""', ""]
    return "\n".join(out)


def describe(res: Dict[str, object]) -> List[str]:
    lines = [f"翻訳のひな形：{res['file']} から {len(res['messages'])} 件（取り出せない書き方 {len(res['skipped'])} 件）"]
    if res["skipped"]:
        lines.append("取り出せない書き方の行: " + "・".join(str(n) for n in res["skipped"]) + "（f 文字列や変数は訳せません）")
    lines.append(NOTE)
    return lines
