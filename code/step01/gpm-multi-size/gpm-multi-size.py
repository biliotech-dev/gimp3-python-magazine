#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-7：複数サイズで書き出し（1回の操作で、いくつもの大きさを書き出す）

サイズは「1080, 640, 320」（長い辺のpx）や「1x, 2x」（倍率）で書く。

セキュリティの方針
- サイズの指定は、数字と「x」だけを読む。式として評価しない（T07）
- サイズは10個まで。長い辺は10000pxまで、倍率は4倍まで。大きすぎる画像は作らない（T03）
- どのサイズも、元の大きさのコピーから1回で縮める（縮めた結果をさらに縮めない）
- 拡大になるサイズは、許可したときだけ作る
- 開いている画像そのものは変えない。保存先の直下にだけ書き、上書きしない（T04・T05）
- メタデータは書き出さない（T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-multi-size"
PLUG_IN_BINARY = "gpm-multi-size"
REPORT_NAME = "gpm-multi-size-report.csv"


def export_sizes(image, out_dir, sizes_text, fmt, quality, allow_upscale):
    out_dir = export.check_out_dir(out_dir)
    specs = layout.parse_size_list(sizes_text)          # 書き出す前に、全部の指定を確かめる
    src = gimp_io.source_path(image) or Path("untitled")
    base = gimp_io.visible_copy(image, fmt)              # 見えている状態の、元の大きさのコピー
    rows = []
    try:
        bw, bh = base.get_width(), base.get_height()
        for i, spec in enumerate(specs):
            gimp_io.progress(i, len(specs), f"書き出し {i + 1}/{len(specs)}")
            label = spec.suffix.lstrip("_@") + ("px" if spec.kind == "edge" else "")
            try:
                w, h = layout.size_for(spec, bw, bh)
                if (w > bw or h > bh) and not allow_upscale:
                    rows.append([label, "飛ばした", f"拡大になるため（元は {bw}x{bh}）", f"{w}x{h}"])
                    continue
                copy = base.duplicate()                  # 毎回、元の大きさから縮める
                try:
                    gimp_io.scale_to(copy, w, h)
                    out = export.reserve_output(out_dir, export.output_name(src, fmt, spec.suffix))
                    try:
                        gimp_io.export_image(copy, out, fmt, quality)
                    except Exception:
                        export.release_output(out)
                        raise
                finally:
                    copy.delete()
                rows.append([label, "OK", out.name, f"{w}x{h}"])
            except Exception as e:  # 1つの失敗で全体を止めない
                rows.append([label, "NG", gimp_io.short_error(e), ""])
        gimp_io.progress(len(specs), len(specs), "書き出し 完了")
    finally:
        base.delete()
    report = export.reserve_output(out_dir, REPORT_NAME)
    write_report(report, ["サイズ", "結果", "保存したファイル／理由", "大きさ"], rows)
    ok = sum(1 for r in rows if r[1] == "OK")
    return ok, len(rows) - ok, report


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "複数サイズで書き出し",
                                   ["output-folder", "sizes", "format", "quality",
                                    "allow-upscale"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        ok, ng, report = export_sizes(
            image,
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("sizes"),
            config.get_property("format"),
            config.get_property("quality"),
            config.get_property("allow-upscale"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"複数サイズで書き出し：成功 {ok} 件／それ以外 {ng} 件。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class MultiSize(Gimp.PlugIn):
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
        procedure.set_menu_label("複数サイズで書き出し...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("開いている画像を、いくつもの大きさで書き出します",
                                    "開いている画像は変えず、コピーを書き出します。メタデータは書き出しません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("sizes", "サイズ（長い辺のpx か 倍率。例: 1080, 640, 2x）", None,
                                      "1080, 640, 320", GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("png", 0, "PNG", "劣化しない。透明を残せます")
        choice.add("jpeg", 1, "JPEG", "写真向き。透明な部分は白になります")
        choice.add("webp", 2, "WebP", "Web向き。小さくなりやすい")
        procedure.add_choice_argument("format", "保存の形式", None, choice, "png",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（JPEG・WebP）", None,
                                   1, 100, 85, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("allow-upscale", "元より大きいサイズも作る", None,
                                       False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MultiSize.__gtype__, sys.argv)
