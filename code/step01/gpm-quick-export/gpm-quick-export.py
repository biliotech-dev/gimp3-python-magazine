#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-6：クイック書き出し（決めた形式で、開いている画像をすぐ書き出す）

メニューは4つです。
- 「PNG で書き出し」「JPEG で書き出し」「WebP で書き出し」：画面を出さずに、すぐ書き出す。
  保存先は、元のファイルと同じ場所の「gpm-export」フォルダ
- 「クイック書き出し（設定）...」：保存先・形式・長い辺・品質を選んで書き出す

セキュリティの方針
- 開いている画像そのものは変えない（コピーを作って書き出す）
- 保存先のフォルダの直下にだけ書く。同じ名前があっても上書きしない（T04・T05）
- gpm-export がリンクやファイルなら使わない（T04）
- 撮影場所・カメラ・日時などのメタデータは書き出さない（T09）
- 大きすぎる画像は書き出さない（T03）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout

PLUG_IN_BINARY = "gpm-quick-export"
PROC_SETTINGS = "plug-in-gpm-quick-export"
# ワンクリック用：(手続きの名前, 形式, 品質, メニューの名前)
PRESETS = {
    "plug-in-gpm-quick-export-png": ("png", 100, "PNG で書き出し"),
    "plug-in-gpm-quick-export-jpeg": ("jpeg", 85, "JPEG で書き出し（品質85）"),
    "plug-in-gpm-quick-export-webp": ("webp", 80, "WebP で書き出し（品質80）"),
}
MENU = "<Image>/File/GPM/クイック書き出し"


def quick_export(image, out_dir, fmt, long_edge=0, quality=85, allow_upscale=False):
    """開いている画像のコピーを、out_dir に書き出す。保存したパスを返す。"""
    copy = gimp_io.visible_copy(image, fmt)
    try:
        w, h = layout.fit_long_edge(copy.get_width(), copy.get_height(), long_edge, allow_upscale)
        gimp_io.scale_to(copy, w, h)
        out = export.reserve_output(out_dir, export.output_name(gimp_io.source_path(image) or Path("untitled"), fmt))
        try:
            gimp_io.export_image(copy, out, fmt, quality)
        except Exception:
            export.release_output(out)
            raise
        return out
    finally:
        copy.delete()


def _finish(procedure, func):
    try:
        out = func()
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"クイック書き出し：{out.parent.name}/{out.name} に保存しました")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


def run_preset(procedure, run_mode, image, drawables, config, data):
    fmt, quality, _ = PRESETS[procedure.get_name()]
    # 画面は出さない。保存先は元のファイルの隣の gpm-export
    return _finish(procedure, lambda: quick_export(
        image, export.quick_folder(gimp_io.source_path(image)), fmt, 0, quality))


def run_settings(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "クイック書き出し（設定）",
                                   ["output-folder", "format", "long-edge", "quality"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    return _finish(procedure, lambda: quick_export(
        image,
        export.check_out_dir(gimp_io.gfile_to_path(config.get_property("output-folder"))),
        config.get_property("format"),
        config.get_property("long-edge"),
        config.get_property("quality")))


class QuickExport(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [*PRESETS, PROC_SETTINGS]

    def _common(self, procedure, label, blurb):
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label(label)
        procedure.add_menu_path(MENU)
        procedure.set_documentation(blurb, "開いている画像は変えず、コピーを書き出します。"
                                    "メタデータは書き出しません。同じ名前があっても上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")

    def do_create_procedure(self, name):
        if name in PRESETS:
            fmt, quality, label = PRESETS[name]
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_preset, None)
            self._common(procedure, label,
                         "元のファイルと同じ場所の gpm-export フォルダへ、すぐ書き出します")
            return procedure
        if name != PROC_SETTINGS:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_settings, None)
        self._common(procedure, "クイック書き出し（設定）...",
                     "保存先・形式・大きさを選んで書き出します")
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("png", 0, "PNG", "劣化しない。透明を残せます")
        choice.add("jpeg", 1, "JPEG", "写真向き。透明な部分は白になります")
        choice.add("webp", 2, "WebP", "Web向き。小さくなりやすい")
        procedure.add_choice_argument("format", "保存の形式", None, choice, "png",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("long-edge", "長い辺(px)。0なら元の大きさ", None,
                                   0, 10000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（JPEG・WebP）", None,
                                   1, 100, 85, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(QuickExport.__gtype__, sys.argv)
