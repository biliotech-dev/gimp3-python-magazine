#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-5：オフライン署名メモ（HMAC-SHA256 見本）の照合を行う（課金や秘密鍵は埋め込まない）。
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, gimp_io
from gpm_core import offsign as OS
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-offsign"
PLUG_IN_BINARY = "gpm-offsign"
ERR = OS.OffSignError
DIALOG = "オフライン署名メモの検証見本を動かす"
MENU = "オフライン署名メモの検証見本を動かす..."
FIELDS = ["license-file", "verify-phrase", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "write": "検証結果メモを書く"}


def finish(procedure, run_mode, written, lines):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    Gimp.displays_flush()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def fail(procedure, e):
    return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))


def work(g):
    OS.refuse_real_model(None)
    lic_p = gimp_io.gfile_to_path(g("license-file"))
    obj = OS.load_license_file(lic_p)
    matched = OS.verify_sample_hmac(obj, g("verify-phrase"), str(obj.get("sig", "")))
    lines = OS.describe(obj, matched)
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "write":
        out_p = gimp_io.gfile_to_path(g("output-folder"))
        if out_p is None:
            raise ERR("保存先のフォルダを選んでください")
        if out_p.is_symlink():
            raise ERR("保存先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
        dst = chosen_base(out_p)
        rep_t = export.reserve_output(dst, "offsign-report.txt")
        try:
            rep_t.write_text(OS.build_report_text(obj, matched), encoding="utf-8")
        except Exception:
            export.release_output(rep_t)
            raise
        lines.append("→ " + rep_t.name)
        return [rep_t], lines
    raise ERR("することの選び方がちがいます")


class Plugin(Gimp.PlugIn):
    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label(MENU)
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_file_argument("license-file", "署名メモ JSON", None,
                                    Gimp.FileChooserAction.OPEN, False, None, rw)
        procedure.add_string_argument("verify-phrase", "確認語", None, "", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        return procedure


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, DIALOG, FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        written, lines = work(config.get_property)
        return finish(procedure, run_mode, written, lines)
    except Exception as e:
        return fail(procedure, e)


Gimp.main(Plugin.__gtype__, sys.argv)
