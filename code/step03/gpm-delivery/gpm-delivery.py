#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-64：納品の仕様チェック（大きさ・形式・色・プロファイル・ファイル名の決まり）

すること
- 仕様書（JSON）を読み、書き出した画像のフォルダの直下のファイルを 1 つずつ照らし合わせて、○ と × の一覧を出す
- 形式は中身の頭で決める。PNG と JPEG は頭だけを読んで、大きさ・色の種類・透明・解像度・ICC プロファイルの名前を見る
- 最初は「見るだけ」。「報告の CSV を書き出す」にすると、保存先のフォルダの直下に delivery-check.csv を書く（上書きしない）

セキュリティと決まり
- 仕様書は JSON だけ。知らない項目・同じ項目の 2 回書きを断る。名前の決まりは正規表現を受けない（T07・ReDoS）
- 画像は開かない。頭の 4MB だけ読み、ICC は 1MB まで。ファイルは 50MB・2,000 個まで（T03）
- シンボリックリンク・隠しファイル・サブフォルダは見ない。報告を、納品のフォルダの中には書かない（T04・T05）
- 画像のファイルは動かさない・名前を変えない・消さない（T05）。結果は目安（T17）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import delivery as D, export, gimp_io
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-delivery"
PLUG_IN_BINARY = "gpm-delivery"
FIELDS = ["spec-file", "image-folder", "output-folder", "mode"]


def make(spec_path, image_dir, out_dir, mode):
    if mode not in D.MODES:
        raise D.SpecError("することの選び方がちがいます")
    if spec_path is None:
        raise D.SpecError("仕様書（.json）を選んでください")
    if image_dir is None or not image_dir.is_dir():
        raise D.SpecError("納品する画像のフォルダを選んでください")
    spec = D.read_spec(spec_path)
    if mode == "write":
        if out_dir is None:
            raise D.SpecError("保存先のフォルダを選んでください")
        if chosen_base(out_dir) == chosen_base(image_dir):
            raise D.SpecError("報告は、納品する画像のフォルダとは別のフォルダに書いてください")
    rows = []
    for name in D.list_files(image_dir):
        try:
            rows.append(D.check_file(name, D.read_info(image_dir / name), spec))
        except D.SpecError as e:
            rows.append(D.check_file(name, None, spec, str(e)))
    out = D.describe(rows, spec)
    if mode == "preview":
        return [], out
    dst = chosen_base(out_dir)
    text = D.report_csv(D.report_rows(rows))
    target = export.reserve_output(dst, D.REPORT)
    try:
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except Exception:
        export.release_output(target)
        raise
    return [target], out + [f"→ {target.name}"]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "納品の仕様チェック", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(gimp_io.gfile_to_path(g("spec-file")), gimp_io.gfile_to_path(g("image-folder")),
                            gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Delivery(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("納品の仕様チェック（大きさ・形式・色・名前）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 書き出したファイルを調べ、報告を書き出すので「ファイル」
        procedure.set_documentation("仕様書（JSON）と、書き出した画像のフォルダを照らし合わせて、○ と × の一覧を出します",
                                    "画像は開かず、変えません。結果は目安です。報告は上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("spec-file", "仕様書（.json）", None, Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_file_argument("image-folder", "納品する画像のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_file_argument("output-folder", "報告の保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(D.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 1, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Delivery.__gtype__, sys.argv)
