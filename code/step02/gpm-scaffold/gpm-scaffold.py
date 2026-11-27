#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-27：プラグインのひな形を作る

すること
- プラグインの名前・メニューの名前・メニューの場所・ダイアログ・翻訳を選ぶと、プラグインのフォルダ、
  GIMP の中で動くテストの土台、翻訳のファイル（po と mo）、README、SECURITY-CHECK の下書きを作る
- 最初は試し運転（作るファイルの一覧を出すだけ）

セキュリティと決まり
- プラグインの名前は、GIMP が受け付ける形（小文字・数字・「-」）だけ。ほかは断って、使える形を勧める
- 文字は repr() で Python の文字列にして入れる。作ったコードは ast で読み直し、値と import を確かめる（T04）
- 新しいフォルダ「名前-project」（あれば「 (2)」）の中にだけ書く。既にあるフォルダには書かない（T05）
- 画像は変えない。ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import gimp_io, scaffold

PLUG_IN_PROC = "plug-in-gpm-scaffold"
PLUG_IN_BINARY = "gpm-scaffold"
FIELDS = ["output-folder", "plugin-id", "menu-label", "kind", "submenu", "author", "with-dialog", "translation",
          "label-ja", "dry-run"]


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "プラグインのひな形を作る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    folder = ""
    try:
        spec = scaffold.make_spec(g("plugin-id"), g("menu-label"), g("kind"), g("submenu"), g("author"),
                                  g("with-dialog"), g("translation"), g("label-ja"))
        files = scaffold.plan(spec)
        lines = scaffold.describe(spec, files)
        if g("dry-run"):
            lines.append("試し運転です。ファイルは作っていません")
        else:
            out_dir = gimp_io.gfile_to_path(g("output-folder"))
            if out_dir is None:
                raise ValueError("保存先のフォルダを選んでください")
            target = scaffold.write_project(out_dir, spec, files)
            folder = target.name
            lines.append(f"「{folder}」を作り、{len(files)} 個のファイルを書きました")
        if spec.translation:
            lines.append(scaffold.NOTE_TRANSLATION)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, folder))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, len(files)))
    return rv


class Scaffold(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("プラグインのひな形を作る...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("プラグインのフォルダ・テストの土台・翻訳のファイルなどを、新しいフォルダに作ります",
                                    "画像は変えません。既にあるフォルダには書きません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "作る場所（フォルダ）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("plugin-id", "プラグインの名前（小文字・数字・-）", None, "my-tool",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("menu-label", "メニューの名前", None, "My Tool...", GObject.ParamFlags.READWRITE)
        kind = Gimp.Choice.new()
        for i, k in enumerate(scaffold.KINDS):
            kind.add(k, i, scaffold.KIND_NAMES[k], "")
        procedure.add_choice_argument("kind", "メニューの場所", None, kind, "image", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("submenu", "メニューのまとまりの名前", None, "My Tools", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("author", "作った人の名前（なくてよい）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("with-dialog", "設定のダイアログをつける", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("translation", "翻訳のファイルをつける", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("label-ja", "日本語のメニューの名前（なくてよい）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（作るファイルの一覧だけ）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("folder", "作ったフォルダの名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "ファイルの数", None, 0, 100, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Scaffold.__gtype__, sys.argv)
