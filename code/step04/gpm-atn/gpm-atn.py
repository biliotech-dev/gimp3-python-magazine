#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-1：Photoshop のアクション（.atn）を読み、移せる手順だけを JSON にする

すること
- .atn（アクションのセット）を読み、命令を 1 つずつ分類して一覧にする
- ぼかし・反転・アンシャープなど、対応が付いているフィルターだけを、ステップ3-1 の JSON にする
- 開く・保存・脚本・パスの参照は移さない。中の場所も開かない
- 最初は「見るだけ」。「報告と JSON を書き出す」にすると、別のフォルダに atn-convert.csv と .gpm-action.json を書く（上書きしない）

セキュリティと決まり
- 自作の読み取りだけ。JavaScript にはしない。外のライブラリを入れない（T02・T10）
- リンクはたどらない。2MB・深さ 8・手順 200・アクション 80 まで（T03）
- 元の .atn は変えない。報告は上書きしない（T05）。結果は目安（T17）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import atn as T, action as A, export, gimp_io
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-atn"
PLUG_IN_BINARY = "gpm-atn"
FIELDS = ["atn-file", "output-folder", "mode"]


def make(atn_path, out_dir, mode):
    if mode not in T.MODES:
        raise T.AtnError("することの選び方がちがいます")
    if atn_path is None:
        raise T.AtnError("アクションのファイル（.atn）を選んでください")
    doc = T.read_atn(atn_path)
    conv = T.convert(doc)
    out = T.describe(conv)
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise T.AtnError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    written = []
    text = T.report_csv(T.report_rows(conv))
    target = export.reserve_output(dst, T.REPORT)
    try:
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except Exception:
        export.release_output(target)
        raise
    written.append(target)
    for rec in conv["recipes"]:
        name = A.file_name(rec["name"])
        target = export.reserve_output(dst, name)
        try:
            with open(target, "w", encoding="utf-8") as f:
                f.write(A.dump(rec))
        except Exception:
            export.release_output(target)
            raise
        written.append(target)
    return written, out + [f"→ {p.name}" for p in written]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "Photoshop のアクションを読む", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(gimp_io.gfile_to_path(g("atn-file")),
                            gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class AtnPlug(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("Photoshop のアクション（.atn）を読み込む...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("Photoshop の .atn を読み、移せるフィルターの手順だけを JSON にします",
                                    "保存や脚本は移しません。中のパスも開きません。結果は目安です。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("atn-file", "アクションのファイル（.atn）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_file_argument("output-folder", "報告の保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(T.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(AtnPlug.__gtype__, sys.argv)
