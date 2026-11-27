#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-1：画像プロセッサー（フォルダの画像を、まとめて形式変換＋リサイズ）

セキュリティの方針
- 元の画像は変えない。入力と保存先は別のフォルダにする（T05）
- 保存先のフォルダの外には書かない。同じ名前があっても上書きしない（T04・T05）
- 開く前に大きさを確かめる。大きすぎる画像・画像でないファイルは飛ばす（T03）
- 撮影場所・カメラ・日時などのメタデータは書き出さない（T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-image-processor"
PLUG_IN_BINARY = "gpm-image-processor"
REPORT_NAME = "gpm-image-processor-report.csv"


def process_folder(src_dir, dst_dir, fmt, long_edge, quality, allow_upscale):
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir)

    def work(src):
        img, info = gimp_io.open_checked(src)
        try:
            if info.format == "gif" and len(img.get_layers()) > 1:
                raise ValueError("アニメーションGIFは対象外です（1枚目だけになるのを防ぐため）")
            gimp_io.apply_orientation(img)     # 向きの情報どおりに回してから
            gimp_io.to_rgb(img)
            if fmt == "jpeg":
                gimp_io.flatten_onto(img, "#FFFFFF")      # JPEG は透明を持てないので白にする
            else:
                gimp_io.merge_layers(img)
            w, h = layout.fit_long_edge(img.get_width(), img.get_height(),
                                        long_edge, allow_upscale)
            gimp_io.scale_to(img, w, h)
            gimp_io.strip_metadata(img)
            out = export.reserve_output(dst_dir, export.output_name(src, fmt))
            try:
                gimp_io.export_image(img, out, fmt, quality)
            except Exception:
                export.release_output(out)
                raise
            return [out.name, f"{info.width}x{info.height}", f"{w}x{h}"]
        finally:
            img.delete()

    rows = gimp_io.run_each(files, work, "変換")
    rows += [[name, "飛ばした", reason] for name, reason in skipped]
    report = export.reserve_output(dst_dir, REPORT_NAME)
    write_report(report, ["元のファイル", "結果", "保存したファイル／理由", "元の大きさ", "新しい大きさ"], rows)
    ok = sum(1 for r in rows if r[1] == "OK")
    return ok, len(rows) - ok, report


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "画像プロセッサー",
                                   ["input-folder", "output-folder", "format",
                                    "long-edge", "quality", "allow-upscale"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        ok, ng, report = process_folder(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("format"),
            config.get_property("long-edge"),
            config.get_property("quality"),
            config.get_property("allow-upscale"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"画像プロセッサー：成功 {ok} 件／それ以外 {ng} 件。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class ImageProcessor(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("画像プロセッサー（一括で形式変換＋リサイズ）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの画像を、まとめて形式変換・リサイズします",
                                    "元の画像は変えず、別のフォルダに保存します。メタデータは書き出しません。",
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
        choice.add("jpeg", 0, "JPEG", "写真向き。透明な部分は白になります")
        choice.add("png", 1, "PNG", "劣化しない。透明を残せます")
        choice.add("webp", 2, "WebP", "Web向き。小さくなりやすい")
        procedure.add_choice_argument("format", "保存の形式", None, choice, "jpeg",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("long-edge", "長い辺(px)。0なら元の大きさ", None,
                                   0, 10000, 1600, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（JPEG・WebP）", None,
                                   1, 100, 85, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("allow-upscale", "小さい画像を拡大する", None,
                                       False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ImageProcessor.__gtype__, sys.argv)
