#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-5：PDFプレゼンテーション（フォルダの画像を、名前の順に1つのPDFにまとめる）

セキュリティの方針
- ページ数と、全部の画素の合計に上限をつける（メモリを使い切らないため。T03）
- 1枚ずつ、開く前に大きさを確かめる（T03）
- 画像のメタデータは消してから PDF にする（T09）
- 保存は別のフォルダに、上書きせずに（T04・T05）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, Gio, GLib, GObject

from gpm_core import export, gimp_io, layout
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-pdf-presentation"
PLUG_IN_BINARY = "gpm-pdf-presentation"
REPORT_NAME = "gpm-pdf-report.csv"
MAX_PAGES = 100
MAX_TOTAL_PIXELS = 400_000_000      # 全ページの合計（例：2000×1500 なら約130ページ分）


def make_pdf(src_dir, dst_dir, long_edge, page_size, name):
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir, max_files=MAX_PAGES)
    images, rows, total_px = [], [], 0
    try:
        for i, src in enumerate(files):
            gimp_io.progress(i, len(files), f"PDF {i + 1}/{len(files)}: {src.name}")
            try:
                img, info = gimp_io.open_checked(src)
            except Exception as e:
                rows.append([src.name, "NG", gimp_io.short_error(e)])
                continue
            try:
                if info.format == "gif" and len(img.get_layers()) > 1:
                    raise ValueError("アニメーションGIFは対象外です")
                gimp_io.apply_orientation(img)
                gimp_io.to_rgb(img)
                gimp_io.flatten_onto(img, "#FFFFFF")
                w, h = layout.fit_long_edge(img.get_width(), img.get_height(), long_edge)
                if total_px + w * h > MAX_TOTAL_PIXELS:
                    raise ValueError("全体の大きさの上限を超えるので入れませんでした（長い辺を小さくしてください）")
                gimp_io.scale_to(img, w, h)
                if page_size == "a4":
                    dpi = layout.a4_resolution(w, h)
                    img.set_resolution(dpi, dpi)
                gimp_io.strip_metadata(img)
            except Exception as e:
                img.delete()
                rows.append([src.name, "NG", gimp_io.short_error(e)])
                continue
            total_px += w * h
            images.append(img)
            rows.append([src.name, "OK", f"{len(images)}ページ目", f"{w}x{h}"])
        if not images:
            raise ValueError("PDF に入れられる画像がありません")
        out = export.reserve_output(dst_dir, export.output_name(name, "pdf"))
        proc = Gimp.get_pdb().lookup_procedure("file-pdf-export-multi")
        cfg = proc.create_config()
        cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
        cfg.set_core_object_array("images", images)
        cfg.set_property("uri", Gio.File.new_for_path(str(out)).get_uri())
        cfg.set_property("fill-background-color", True)
        result = proc.run(cfg)
        if result.index(0) != Gimp.PDBStatusType.SUCCESS:
            export.release_output(out)
            raise RuntimeError("PDF の書き出しに失敗しました")
    finally:
        for img in images:
            img.delete()
    rows += [[n, "飛ばした", reason] for n, reason in skipped]
    report = export.reserve_output(dst_dir, REPORT_NAME)
    write_report(report, ["ファイル", "結果", "ページ／理由", "大きさ"], rows)
    return out, len(images), report


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "PDFプレゼンテーション",
                                   ["input-folder", "output-folder", "pdf-name",
                                    "long-edge", "page-size"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        out, pages, report = make_pdf(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("long-edge"), config.get_property("page-size"),
            config.get_property("pdf-name") or "presentation")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"PDFプレゼンテーション：{pages} ページの {out.name} を保存しました。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class PdfPresentation(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("PDFプレゼンテーション（画像を1つのPDFに）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの画像を、名前の順に1つのPDFにまとめます",
                                    "元の画像は変えません。画像のメタデータは入れません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力とは別）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("pdf-name", "PDF の名前", None, "presentation",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("long-edge", "画像の長い辺(px)。0なら元の大きさ", None,
                                   0, 6000, 2000, GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("a4", 0, "A4 に収める", "どのページも、向きに合わせた A4 の枠に収まる大きさにします")
        choice.add("image", 1, "画像の解像度のまま", "画像についている解像度で大きさが決まります")
        procedure.add_choice_argument("page-size", "ページの大きさ", None, choice, "a4",
                                      GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(PdfPresentation.__gtype__, sys.argv)
