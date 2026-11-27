#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ5-1：素材パックの一覧・権利メモ・SHA256 と配布 ZIP を手元に作る（価格や販売は扱わない）。
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, gimp_io, ledger
from gpm_core import packkit as PK
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-packkit"
PLUG_IN_BINARY = "gpm-packkit"
ERR = PK.PackKitError
DIALOG = "素材パックを安全にまとめて配布する見本"
MENU = "素材パックを安全にまとめて配布する見本..."
FIELDS = ["source-folder", "pack-name", "license-name", "author-name", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "write": "一覧と SHA256 と ZIP を作る"}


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
    PK.refuse_real_model(None)
    src_p = gimp_io.gfile_to_path(g("source-folder"))
    rows = PK.scan_assets(src_p, g("pack-name"), g("license-name"), g("author-name"))
    lines = PK.describe(rows)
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
        csv_t = export.reserve_output(dst, "pack-manifest.csv")
        notice_t = export.reserve_output(dst, "PACK-NOTICE.txt")
        zip_t = export.reserve_output(dst, f"{rows[0]['pack']}.zip")
        try:
            notice_txt = PK.build_notice_text(rows)
            csv_t.write_text(ledger.report_csv(PK.manifest_rows(rows)), encoding="utf-8")
            notice_t.write_text(notice_txt, encoding="utf-8")
            PK.write_zip_bytes(zip_t, rows, notice_txt)
        except Exception:
            for t in (csv_t, notice_t, zip_t):
                export.release_output(t)
            raise
        lines.append("→ " + csv_t.name + " / " + notice_t.name + " / " + zip_t.name)
        return [csv_t, notice_t, zip_t], lines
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
        procedure.add_file_argument("source-folder", "素材のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        procedure.add_string_argument("pack-name", "パック名", None, "sample-pack", rw)
        procedure.add_string_argument("license-name", "ライセンス", None, "CC0-1.0", rw)
        procedure.add_string_argument("author-name", "作者名", None, "biliotech", rw)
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
