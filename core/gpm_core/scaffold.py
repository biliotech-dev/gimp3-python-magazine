# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-27：プラグインのひな形を作る（GIMP なしで動く部分）。

- 質問の答え（名前・メニューの名前・メニューの場所・ダイアログ・翻訳）から、プラグインのフォルダ・テストの土台・
  翻訳のファイル・README・SECURITY-CHECK の下書きを作る
- 名前（プラグインの ID）は、GIMP が受け付ける形（小文字・数字・「-」）だけにする。ほかは断って、使える形を勧める
- メニューの名前などの文字は、コードに入れるとき repr() で Python の文字列にする。そのまま埋めこまない（T04 の続き：
  コードへの差しこみ）。作ったコードは ast で読み直して、文字列が入れた値と同じか、決まった形の呼び出ししかないかを確かめる
- 書き出しは新しいフォルダ「ID-project」（あれば「 (2)」）の中だけ。既にあるフォルダには書かない（T05）
"""
from __future__ import annotations

import ast
import re
import shutil
import struct
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ID_RE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
ID_MIN, ID_MAX = 3, 40
LABEL_MAX = 60
SUBMENU_MAX = 30
AUTHOR_MAX = 60
KINDS = {"file": "<Image>/File", "layer": "<Image>/Layer", "image": "<Image>/Image"}
KIND_NAMES = {"file": "ファイル（ファイルを書くツール）", "layer": "レイヤー（新しいレイヤーを足すツール）",
              "image": "画像（ほかの変更・点検）"}
RESERVED_IDS = {"gimp", "script-fu", "python-eval", "python-console"}
# Windows でファイル名・フォルダ名に使えない名前（大文字・小文字を問わず、「.」のあとの拡張子があっても同じ）
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{n}" for p in ("COM", "LPT") for n in "123456789\u00b9\u00b2\u00b3"}
BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}
MAX_FOLDERS = 100
NOTE_TRANSLATION = "翻訳の表示は、日本語の環境の GIMP で確かめてください（画面では未検証）"


class ScaffoldError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    plugin_id: str
    label: str
    kind: str = "image"
    submenu: str = "My Tools"
    author: str = ""
    dialog: bool = True
    translation: bool = True
    label_ja: str = ""
    year: int = 2026

    @property
    def proc(self) -> str:
        return "plug-in-" + self.plugin_id

    @property
    def menu_path(self) -> str:
        return f"{KINDS[self.kind]}/{self.submenu}"


# ---- 入力の確かめ ----------------------------------------------------------

def suggest_id(raw: str) -> str:
    """使えない名前から、使える形の案を作る（勝手には使わない。結果の文で勧めるだけ）。"""
    s = unicodedata.normalize("NFKC", raw or "").lower()
    s = re.sub(r"[\s_.]+", "-", s)
    s = re.sub(r"[^a-z0-9-]", "", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    s = re.sub(r"^[0-9-]+", "", s)
    return s[:ID_MAX].rstrip("-")


def windows_reserved(name: str) -> bool:
    """Windows の予約名（CON・PRN・AUX・NUL・COM1〜9・LPT1〜9）か。大文字・小文字、拡張子のあるなしを問わない。"""
    stem = (name or "").split(".", 1)[0].rstrip(" ")
    return stem.upper() in WINDOWS_RESERVED


def check_id(raw: str) -> str:
    s = raw or ""
    if windows_reserved(s.strip()):
        raise ScaffoldError(f"「{s.strip()}」は Windows でファイル名に使えない名前（CON・PRN・AUX・NUL・COM1〜9・LPT1〜9）なので、使えません")
    if s in RESERVED_IDS:
        raise ScaffoldError(f"「{s}」は GIMP の中で使われている名前なので、使えません")
    if not (ID_MIN <= len(s) <= ID_MAX) or not ID_RE.fullmatch(s):
        hint = suggest_id(s)
        tip = f"（たとえば「{hint}」）" if hint and ID_RE.fullmatch(hint) and len(hint) >= ID_MIN else ""
        raise ScaffoldError(f"プラグインの名前は、小文字の英字で始まる {ID_MIN}〜{ID_MAX} 文字の、小文字・数字・「-」だけにしてください{tip}")
    return s


def id_naive(raw: str) -> str:
    """失敗の見本：前後の空白を取るだけ（使わない）。"""
    return raw.strip()


def _clean_text(raw: str, what: str, max_len: int, allow_empty: bool = False) -> str:
    s = unicodedata.normalize("NFC", raw or "").strip()
    if not s and allow_empty:
        return ""
    if not s or len(s) > max_len:
        raise ScaffoldError(f"{what}は 1〜{max_len} 文字にしてください")
    for ch in s:
        if unicodedata.category(ch) == "Cc" or ord(ch) in BIDI:
            raise ScaffoldError(f"{what}に、改行や見えない制御の文字は使えません")
    return s


def check_label(raw: str) -> str:
    return _clean_text(raw, "メニューの名前", LABEL_MAX)


def check_submenu(raw: str) -> str:
    s = _clean_text(raw, "メニューのまとまりの名前", SUBMENU_MAX)
    if any(c in s for c in "/<>_"):
        raise ScaffoldError("メニューのまとまりの名前に「/」「<」「>」「_」は使えません")
    return s


def make_spec(plugin_id: str, label: str, kind: str = "image", submenu: str = "My Tools", author: str = "",
              dialog: bool = True, translation: bool = True, label_ja: str = "", year: int = 2026) -> Spec:
    if kind not in KINDS:
        raise ScaffoldError(f"メニューの場所は {'・'.join(KINDS)} のどれかです")
    return Spec(check_id(plugin_id), check_label(label), kind, check_submenu(submenu),
                _clean_text(author, "作った人の名前", AUTHOR_MAX, allow_empty=True), bool(dialog), bool(translation),
                _clean_text(label_ja, "日本語のメニューの名前", LABEL_MAX, allow_empty=True) if translation else "",
                int(year))


# ---- コードを作る ----------------------------------------------------------

PLUGIN_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
"""GPM のひな形で作ったプラグイン。ここに、何をするツールかを書きます。"""
import sys

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, GObject

PLUG_IN_PROC = @@PROC@@
PLUG_IN_BINARY = @@BINARY@@
MENU_LABEL = @@LABEL@@
MENU_PATH = @@MENU_PATH@@
AUTHOR = @@AUTHOR@@
YEAR = @@YEAR@@
USE_DIALOG = @@DIALOG@@
TRANSLATION_DOMAIN = @@DOMAIN@@


def show_dialog(procedure, config):
    gi.require_version("GimpUi", "3.0")
    from gi.repository import GimpUi
    GimpUi.init(PLUG_IN_BINARY)
    dialog = GimpUi.ProcedureDialog.new(procedure, config, MENU_LABEL)
    dialog.fill(None)
    ok = dialog.run()
    dialog.destroy()
    return bool(ok)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE and USE_DIALOG:
        if not show_dialog(procedure, config):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    amount = config.get_property("amount")
    # ここに処理を書きます。いまは画像を変えずに、結果の文だけを返します
    message = f"{MENU_LABEL}: amount={amount}"
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, message))
    return rv


class Plugin(Gimp.PlugIn):
    def do_set_i18n(self, name):
        if TRANSLATION_DOMAIN is None:
            return False
        return True, TRANSLATION_DOMAIN, "locale"

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label(MENU_LABEL)
        procedure.add_menu_path(MENU_PATH)
        procedure.set_documentation(MENU_LABEL, "", None)
        procedure.set_attribution(AUTHOR, AUTHOR, YEAR)
        procedure.add_int_argument("amount", "Amount", None, 0, 100, 50, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("message", "Message", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Plugin.__gtype__, sys.argv)
'''

TEST_TEMPLATE = '''# GIMP のバッチモードで動かすテスト（GPM のひな形で作ったもの）
from gi.repository import Gimp

PROC = @@PROC@@
LABEL = @@LABEL@@
MENU_PATH = @@MENU_PATH@@


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("  ○", msg)


proc = Gimp.get_pdb().lookup_procedure(PROC)
check(proc is not None, "手続きが登録された")
check(proc.get_menu_label() == LABEL, "メニューの名前")
check(MENU_PATH in proc.get_menu_paths(), "メニューの場所")
img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "bg", 64, 64, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)
cfg = proc.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("image", img)
cfg.set_property("amount", 7)
r = proc.run(cfg)
check(r.index(0) == Gimp.PDBStatusType.SUCCESS, "動いた")
check(r.index(1) == LABEL + ": amount=7", "設定が届いた")
check(len(img.get_layers()) == 1, "画像は変えていない")
img.delete()
print("GPM-TEST-OK")
'''


def _fill(template: str, values: Dict[str, object]) -> str:
    """ひな形の @@名前@@ を、1 回の置きかえで埋める（入れた値の中の @@…@@ は、もう一度は置きかえない）。"""
    def one(m):
        if m.group(1) not in values:
            raise ScaffoldError(f"ひな形に、埋める値のない場所があります：{m.group(1)}")
        return repr(values[m.group(1)])          # どの値も Python の値の書き方（repr）で入れる
    return re.sub(r"@@([A-Z_]+)@@", one, template)


def plugin_values(spec: Spec) -> Dict[str, object]:
    return {"PROC": spec.proc, "BINARY": spec.plugin_id, "LABEL": spec.label, "MENU_PATH": spec.menu_path,
            "AUTHOR": spec.author or "Your Name", "YEAR": str(spec.year), "DIALOG": spec.dialog,
            "DOMAIN": spec.plugin_id if spec.translation else None}


def render_plugin(spec: Spec) -> str:
    return _fill(PLUGIN_TEMPLATE, plugin_values(spec))


def render_plugin_naive(spec: Spec) -> str:
    """失敗の見本：文字をそのまま「"」で囲んで埋めこむ（使わない）。"""
    out = PLUGIN_TEMPLATE
    for k, v in plugin_values(spec).items():
        out = out.replace(f"@@{k}@@", f'"{v}"' if isinstance(v, str) else repr(v))
    return out


def render_test(spec: Spec) -> str:
    return _fill(TEST_TEMPLATE, {"PROC": spec.proc, "LABEL": spec.label, "MENU_PATH": spec.menu_path})


ALLOWED_IMPORTS = {"sys", "gi", "gi.repository"}
FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "globals", "locals"}


def verify_source(src: str, expected: Dict[str, object]) -> List[str]:
    """作ったコードを読み直す。問題の一覧を返す（空なら問題なし）。"""
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"Python として読めません（{e.msg}、{e.lineno} 行目）"]
    problems = []
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.isupper():
                try:
                    found[name] = ast.literal_eval(node.value)
                except ValueError:
                    problems.append(f"{name} が、ただの値になっていません")
    for name, value in expected.items():
        if found.get(name, object()) != value:
            problems.append(f"{name} が、入れた値と違います")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m not in ALLOWED_IMPORTS:
                    problems.append(f"決めていない import があります：{m}（{node.lineno} 行目）")
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            problems.append(f"使わない関数があります：{node.id}（{node.lineno} 行目）")
    return problems


def expected_constants(spec: Spec) -> Dict[str, object]:
    v = plugin_values(spec)
    return {"PLUG_IN_PROC": v["PROC"], "PLUG_IN_BINARY": v["BINARY"], "MENU_LABEL": v["LABEL"],
            "MENU_PATH": v["MENU_PATH"], "AUTHOR": v["AUTHOR"], "YEAR": v["YEAR"], "USE_DIALOG": v["DIALOG"],
            "TRANSLATION_DOMAIN": v["DOMAIN"]}


# ---- 翻訳 ------------------------------------------------------------------

def po_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def render_po(spec: Spec) -> str:
    head = ('msgid ""\nmsgstr ""\n"Project-Id-Version: ' + po_escape(spec.plugin_id) + '\\n"\n'
            '"Language: ja\\n"\n"MIME-Version: 1.0\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
            '"Content-Transfer-Encoding: 8bit\\n"\n')
    items = [(spec.label, spec.label_ja), ("Amount", ""), ("Message", "")]
    body = "".join(f'\nmsgid "{po_escape(a)}"\nmsgstr "{po_escape(b)}"\n' for a, b in items)
    return head + body


def compile_mo(pairs: Dict[str, str]) -> bytes:
    """gettext の .mo を作る（訳のあるものだけ。標準の形式どおり、msgid の順に並べる）。"""
    items = sorted((k.encode("utf-8"), v.encode("utf-8")) for k, v in pairs.items() if v or k == "")
    n = len(items)
    o_ids, o_strs = 28, 28 + 8 * n
    data_at = o_strs + 8 * n
    ids_tab = strs_tab = data = b""
    for k, _ in items:
        ids_tab += struct.pack("<II", len(k), data_at + len(data))
        data += k + b"\0"
    for _, v in items:
        strs_tab += struct.pack("<II", len(v), data_at + len(data))
        data += v + b"\0"
    return struct.pack("<7I", 0x950412DE, 0, n, o_ids, o_strs, 0, 0) + ids_tab + strs_tab + data


def read_mo(raw: bytes) -> Dict[str, str]:
    """テスト用：.mo を読む。"""
    magic, _, n, o_ids, o_strs = struct.unpack("<5I", raw[:20])
    if magic != 0x950412DE:
        raise ScaffoldError(".mo ではありません")
    out = {}
    for i in range(n):
        kl, ko = struct.unpack("<II", raw[o_ids + 8 * i:o_ids + 8 * i + 8])
        vl, vo = struct.unpack("<II", raw[o_strs + 8 * i:o_strs + 8 * i + 8])
        out[raw[ko:ko + kl].decode("utf-8")] = raw[vo:vo + vl].decode("utf-8")
    return out


# ---- フォルダとファイル ----------------------------------------------------

def render_readme(spec: Spec) -> str:
    lines = [f"# {spec.plugin_id}", "", f"GPM のひな形で作ったプラグインです。メニューは「{spec.menu_path}」→「{spec.label}」。", "",
             "## 入れかた", "",
             f"`{spec.plugin_id}` のフォルダを、そのまま GIMP のプラグインのフォルダにコピーします。"
             "フォルダの名前と、中の .py の名前は同じでないと、GIMP は読みこみません。", "",
             "## テスト", "", f"`tests/test_{spec.plugin_id}.py` は、GIMP のバッチモードで動かすテストの土台です。", "",
             "## 次にすること", "", "- `run()` の中に処理を書く", "- SECURITY-CHECK.md の「未」を埋める"]
    if spec.translation:
        lines += ["- `po/ja.po` の訳を埋め、.mo を作り直す（" + NOTE_TRANSLATION + "）"]
    return "\n".join(lines) + "\n"


def render_security(spec: Spec) -> str:
    rows = ["元の画像の変更", "上書き", "入力の確かめ", "ファイルの読み込み", "ネットへの接続", "外部コマンド", "AI",
            "eval / exec / pickle", "秘密情報", "外部ライブラリ", "自動テスト（GIMP の中）", "Windows・macOS"]
    out = [f"# セキュリティチェック：{spec.plugin_id}", "", "| 項目 | 結果 | メモ |", "|---|---|---|"]
    out += [f"| {r} | 未 |  |" for r in rows]
    return "\n".join(out) + "\n"


def plan(spec: Spec) -> List[Tuple[str, bytes]]:
    """作るファイルの一覧（プロジェクトのフォルダからの相対の場所と中身）。"""
    pid = spec.plugin_id
    src = render_plugin(spec)
    problems = verify_source(src, expected_constants(spec))
    if problems:
        raise ScaffoldError("作ったコードに問題があります：" + "／".join(problems))
    files = [(f"{pid}/{pid}.py", src.encode("utf-8")),
             (f"tests/test_{pid}.py", render_test(spec).encode("utf-8")),
             ("README.md", render_readme(spec).encode("utf-8")),
             ("SECURITY-CHECK.md", render_security(spec).encode("utf-8"))]
    if spec.translation:
        files.append(("po/ja.po", render_po(spec).encode("utf-8")))
        if spec.label_ja:
            mo = compile_mo({"": "Content-Type: text/plain; charset=UTF-8\n", spec.label: spec.label_ja})
            files.append((f"{pid}/locale/ja/LC_MESSAGES/{pid}.mo", mo))
    return files


def folder_candidates(spec: Spec):
    base = f"{spec.plugin_id}-project"
    yield base
    for i in range(2, MAX_FOLDERS + 1):
        yield f"{base} ({i})"


def write_project(out_dir, spec: Spec, files: Sequence[Tuple[str, bytes]]) -> Path:
    """新しいフォルダを作って、その中にだけ書く。途中で失敗したら、この回で作ったものだけを消す。"""
    base = Path(out_dir)
    if base.is_symlink() or not base.is_dir():
        raise ScaffoldError(f"保存先のフォルダがありません（リンクは使えません）: {base.name}")
    base = base.resolve()
    for name in folder_candidates(spec):
        target = base / name
        try:
            target.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise ScaffoldError("フォルダの名前を決められませんでした")
    try:
        for rel, data in files:
            p = (target / rel).resolve()
            if target not in p.parents:
                raise ScaffoldError(f"フォルダの外には書きません：{rel}")
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "xb") as f:
                f.write(data)
            if rel.endswith(f"/{spec.plugin_id}.py"):
                p.chmod(0o755)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)       # この回で作ったばかりのフォルダだけ
        raise
    return target


def write_project_naive(out_dir, spec: Spec, files: Sequence[Tuple[str, bytes]]) -> Path:
    """失敗の見本：いつも同じフォルダに、上書きで書く（使わない）。"""
    target = Path(out_dir) / f"{spec.plugin_id}-project"
    for rel, data in files:
        p = target / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return target


def describe(spec: Spec, files: Sequence[Tuple[str, bytes]]) -> List[str]:
    lines = [f"プラグインのひな形：{spec.plugin_id}（手続き {spec.proc}）",
             f"メニュー：{spec.menu_path} → {spec.label}",
             f"ダイアログ：{'あり' if spec.dialog else 'なし'}／翻訳：{'あり' if spec.translation else 'なし'}"]
    lines += [f"  {rel}（{len(data):,} バイト）" for rel, data in files]
    return lines
