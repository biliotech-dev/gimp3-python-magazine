#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-3：3 つの OS と導入形態ごとの配置先・権限・SHA256 の計画を作る（OS の仕組みは自動で書き換えない）。
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, gimp_io
from gpm_core import pkgplace as PP
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-pkgplace"
PLUG_IN_BINARY = "gpm-pkgplace"
ERR = PP.PkgPlaceError
DIALOG = "配布先パス・権限・ハッシュの配置計画を作る"
MENU = "配布先パス・権限・ハッシュの配置計画を作る..."
FIELDS = ["plugin-folder", "target-kind", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "write": "配置計画メモを書く"}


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
    PP.refuse_real_model(None)
    src_p = gimp_io.gfile_to_path(g("plugin-folder"))
    plan = PP.inspect_plugin_dir(src_p, g("target-kind"))
    lines = PP.describe(plan)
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
        plan_t = export.reserve_output(dst, "install-plan.txt")
        try:
            plan_t.write_text(PP.build_plan_text(plan), encoding="utf-8")
        except Exception:
            export.release_output(plan_t)
            raise
        lines.append("→ " + plan_t.name)
        return [plan_t], lines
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
        procedure.add_file_argument("plugin-folder", "プラグインのフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        kind = Gimp.Choice.new()
        for i, (k, info) in enumerate(PP.TARGETS.items()):
            kind.add(k, i, info["label"], "")
        procedure.add_choice_argument("target-kind", "導入形態", None, kind, "linux-flatpak", rw)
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
