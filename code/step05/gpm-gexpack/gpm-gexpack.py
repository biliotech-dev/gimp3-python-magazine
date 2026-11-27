#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-9：プラグインのフォルダから、拡張機能パッケージ（.gex）の下書きと SHA256 の控えを作る（GIMP へ自動では入れない）。
"""

import sys
import datetime

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, gimp_io
from gpm_core import gexpack as M
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-gexpack"
PLUG_IN_BINARY = "gpm-gexpack"
ERR = M.GexPackError
DIALOG = "拡張機能パッケージ（.gex）の下書きを作る"
MENU = "拡張機能パッケージ（.gex）の下書きを作る..."
FIELDS = ["plugin-folder", "ext-id", "ext-name", "summary", "version", "license", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "write": ".gex と控えを書く"}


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


def out_dir(g):
    out_p = gimp_io.gfile_to_path(g("output-folder"))
    if out_p is None:
        raise ERR("保存先のフォルダを選んでください")
    if out_p.is_symlink():
        raise ERR("保存先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
    return chosen_base(out_p)


def write_text(dst, name, body, written):
    t = export.reserve_output(dst, name)
    try:
        t.write_text(body, encoding="utf-8")
    except Exception:
        export.release_output(t)
        raise
    written.append(t)
    return t


def write_bytes(dst, name, body, written):
    t = export.reserve_output(dst, name)
    try:
        t.write_bytes(body)
    except Exception:
        export.release_output(t)
        raise
    written.append(t)
    return t

def work(g):
    M.refuse_real_model(None)
    meta = M.check_fields(g("ext-id"), g("ext-name"), g("summary"), g("version"),
                          datetime.date.today().isoformat(), g("license"))
    col = M.collect_plugin(gimp_io.gfile_to_path(g("plugin-folder")))
    built = M.build_gex_bytes(meta, col)
    lines = M.describe(meta, col, built)
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "write":
        dst = out_dir(g)
        written = []
        gex = write_bytes(dst, f"{meta['id']}-{meta['version']}.gex", built["data"], written)
        write_text(dst, gex.name + ".sha256.txt", M.build_sums_text(gex.name, built), written)
        lines += ["→ " + t.name for t in written]
        return written, lines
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
        procedure.add_file_argument("plugin-folder", "まとめるプラグインのフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        procedure.add_string_argument("ext-id", "拡張機能の ID（例 org.example.my-plugin）", None, "", rw)
        procedure.add_string_argument("ext-name", "名前", None, "", rw)
        procedure.add_string_argument("summary", "ひとこと説明", None, "", rw)
        procedure.add_string_argument("version", "版（例 1.0.0）", None, "1.0.0", rw)
        procedure.add_string_argument("license", "ライセンス（MIT など）", None, "MIT", rw)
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
