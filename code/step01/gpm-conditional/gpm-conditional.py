#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-3：条件付きアクション（縦長ならこう、横長ならこう）

条件と「すること」は、JSON の手順書（レシピ）に書く。
同梱の recipes/ の2つか、自分で書いた JSON を選ぶ。

セキュリティの方針
- レシピは JSON だけ。中身は決まった項目・範囲しか受け付けない（T07）
- 元の画像は変えない。別のフォルダに、上書きせずに保存する（T04・T05）
- 開く前に大きさを確かめる（T03）。メタデータは書き出さない（T09）
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout, recipe
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-conditional"
PLUG_IN_BINARY = "gpm-conditional"
REPORT_NAME = "gpm-conditional-report.csv"
HERE = Path(__file__).resolve().parent
PRESETS = {"orientation": HERE / "recipes" / "orientation.json",
           "square-pad": HERE / "recipes" / "square-pad.json"}


def load_recipe(preset, recipe_path):
    if preset == "custom":
        if recipe_path is None:
            raise ValueError("「自分のレシピ」を選んだときは、JSON ファイルを選んでください")
        if recipe_path.suffix.lower() != ".json":
            raise ValueError("レシピは .json のファイルだけを使えます")
        return recipe.load_recipe_file(recipe_path)
    return recipe.load_recipe_file(PRESETS[preset])


def process_folder(src_dir, dst_dir, rec):
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir)
    ruled_out = []

    def work(src):
        img, info = gimp_io.open_checked(src)
        try:
            if info.format == "gif" and len(img.get_layers()) > 1:
                raise ValueError("アニメーションGIFは対象外です")
            gimp_io.apply_orientation(img)
            w0, h0 = img.get_width(), img.get_height()
            rule, act = recipe.choose_action(rec, info.format, w0, h0)
            if act["skip"]:
                ruled_out.append(src.name)
                return ["", rule, f"{w0}x{h0}", "（ルールで飛ばした）"]
            gimp_io.to_rgb(img)
            if act["format"] == "jpeg" or act["pad"]:
                gimp_io.flatten_onto(img, act["background"])
            else:
                gimp_io.merge_layers(img)
            if "max_width" in act and "max_height" in act:
                w, h = layout.fit_within(w0, h0, act["max_width"], act["max_height"], act["allow_upscale"])
            else:
                w, h = layout.fit_long_edge(w0, h0, act["long_edge"], act["allow_upscale"])
            gimp_io.scale_to(img, w, h)
            if act["pad"]:
                gimp_io.pad_to(img, act["max_width"], act["max_height"], act["background"])
            gimp_io.strip_metadata(img)
            out = export.reserve_output(dst_dir, export.output_name(src, act["format"], act["suffix"]))
            try:
                gimp_io.export_image(img, out, act["format"], act["quality"])
            except Exception:
                export.release_output(out)
                raise
            return [out.name, rule, f"{w0}x{h0}", f"{img.get_width()}x{img.get_height()}"]
        finally:
            img.delete()

    rows = gimp_io.run_each(files, work, "条件付きアクション")
    for r in rows:
        if r[0] in ruled_out:
            r[1] = "ルールで飛ばした"
    rows += [[name, "飛ばした", reason] for name, reason in skipped]
    report = export.reserve_output(dst_dir, REPORT_NAME)
    write_report(report, ["元のファイル", "結果", "保存したファイル／理由", "使ったルール", "元の大きさ", "新しい大きさ"], rows)
    return sum(1 for r in rows if r[1] == "OK"), report


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "条件付きアクション",
                                   ["input-folder", "output-folder", "preset", "recipe-file"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        rec = load_recipe(config.get_property("preset"),
                          gimp_io.gfile_to_path(config.get_property("recipe-file")))
        ok, report = process_folder(gimp_io.gfile_to_path(config.get_property("input-folder")),
                                    gimp_io.gfile_to_path(config.get_property("output-folder")),
                                    rec)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"条件付きアクション：{ok} 件を保存しました。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class Conditional(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("条件付きアクション（縦長ならこう、横長ならこう）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("画像の向きや大きさで、処理を切り替えて一括で保存します",
                                    "条件は JSON のレシピに書きます。元の画像は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力とは別）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("orientation", 0, "向きで分ける", "縦長・横長・正方形で大きさを変えます")
        choice.add("square-pad", 1, "正方形にそろえる", "白い余白をつけて 1080×1080 にします")
        choice.add("custom", 2, "自分のレシピ（JSON）", "下で選んだ JSON を使います")
        procedure.add_choice_argument("preset", "レシピ", None, choice, "orientation",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("recipe-file", "自分のレシピ（.json）", None,
                                    Gimp.FileChooserAction.OPEN, True, None,
                                    GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Conditional.__gtype__, sys.argv)
