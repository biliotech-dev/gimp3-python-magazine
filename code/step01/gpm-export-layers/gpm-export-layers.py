#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-8：レイヤーをファイルへ書き出し（レイヤーを1枚ずつ、別のファイルにする）

セキュリティの方針
- レイヤーの名前は信用しない。../ や / や Windows の予約名をファイル名に使えない形に直す（T04）
- 大文字と小文字だけが違う名前も重ならないようにする。同じ名前があっても上書きしない（T05）
- レイヤーは500枚まで。大きすぎる画像は作らない（T03）
- 開いている画像そのものは変えない。保存先の直下にだけ書く（T04・T05）
- メタデータは書き出さない（T09）
- 一覧（CSV）のレイヤー名は、式として動かないようにする（CSV インジェクション）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-export-layers"
PLUG_IN_BINARY = "gpm-export-layers"
REPORT_NAME = "gpm-export-layers-report.csv"


def export_layers(image, out_dir, fmt, unit, fit, visible_only, numbered, quality):
    out_dir = export.check_out_dir(out_dir)
    gimp_io.check_image_size(image.get_width(), image.get_height())
    work = image.duplicate()          # 元の画像には触れない
    rows = []
    try:
        gimp_io.to_rgb(work)
        items = gimp_io.walk_layers(work, unit, visible_only)
        if not items:
            raise ValueError("書き出すレイヤーがありません")
        stems = export.layer_file_stems([label for label, _ in items], numbered)  # 500枚までを確かめる
        for i, ((label, layer), stem) in enumerate(zip(items, stems)):
            gimp_io.progress(i, len(items), f"書き出し {i + 1}/{len(items)}")
            try:
                one = gimp_io.layer_to_image(work, layer, fit)
                if one is None:
                    rows.append([label, "飛ばした", "キャンバスの外にあるため", ""])
                    continue
                try:
                    if fmt == "jpeg":
                        gimp_io.flatten_onto(one, "#FFFFFF")
                    out = export.reserve_output(out_dir, stem + export.FORMAT_EXT[fmt])
                    try:
                        gimp_io.export_image(one, out, fmt, quality)
                    except Exception:
                        export.release_output(out)
                        raise
                    rows.append([label, "OK", out.name, f"{one.get_width()}x{one.get_height()}"])
                finally:
                    one.delete()
            except Exception as e:  # 1枚の失敗で全体を止めない
                rows.append([label, "NG", gimp_io.short_error(e), ""])
        gimp_io.progress(len(items), len(items), "書き出し 完了")
    finally:
        work.delete()
    report = export.reserve_output(out_dir, REPORT_NAME)
    write_report(report, ["レイヤー", "結果", "保存したファイル／理由", "大きさ"], rows)
    ok = sum(1 for r in rows if r[1] == "OK")
    return ok, len(rows) - ok, report


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤーをファイルへ書き出し",
                                   ["output-folder", "format", "unit", "fit", "visible-only",
                                    "numbered", "quality"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        ok, ng, report = export_layers(
            image,
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("format"),
            config.get_property("unit"),
            config.get_property("fit"),
            config.get_property("visible-only"),
            config.get_property("numbered"),
            config.get_property("quality"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"レイヤーをファイルへ書き出し：成功 {ok} 件／それ以外 {ng} 件。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class ExportLayers(Gimp.PlugIn):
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
        procedure.set_menu_label("レイヤーをファイルへ書き出し...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("レイヤーを1枚ずつ、別のファイルに書き出します",
                                    "開いている画像は変えません。メタデータは書き出しません。同じ名前があっても上書きしません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("png", 0, "PNG", "劣化しない。透明を残せます")
        fmt.add("webp", 1, "WebP", "Web向き。透明を残せます")
        fmt.add("jpeg", 2, "JPEG", "透明な部分は白になります")
        procedure.add_choice_argument("format", "保存の形式", None, fmt, "png",
                                      GObject.ParamFlags.READWRITE)
        unit = Gimp.Choice.new()
        unit.add("top", 0, "一番上の階層ごと（グループは1枚にまとめる）", "")
        unit.add("leaf", 1, "グループの中まで1枚ずつ", "")
        procedure.add_choice_argument("unit", "書き出す単位", None, unit, "top",
                                      GObject.ParamFlags.READWRITE)
        fit = Gimp.Choice.new()
        fit.add("layer", 0, "レイヤーの大きさで切り抜く", "")
        fit.add("canvas", 1, "キャンバスの大きさのまま", "")
        procedure.add_choice_argument("fit", "画像の大きさ", None, fit, "layer",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("visible-only", "見えているレイヤーだけ", None,
                                       True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("numbered", "名前の前に、上からの番号をつける", None,
                                       True, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（JPEG・WebP）", None,
                                   1, 100, 90, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ExportLayers.__gtype__, sys.argv)
