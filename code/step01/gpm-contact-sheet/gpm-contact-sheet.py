#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-4：コンタクトシート（フォルダの画像を、格子状に並べた一覧の画像にする）

セキュリティの方針
- 用紙の大きさは、作る前に計算して上限を確かめる（T03）
- 1枚ずつ、開く前に大きさを確かめる（T03）
- ファイル名を画像に書くときは、見えない文字を除き、長さを切る（T03）
- ファイル名には個人の名前や場所が入っていることがある。書かない設定も選べる（T09）
- 保存は別のフォルダに、上書きせずに（T04・T05）。メタデータは書き出さない（T09）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout
from gpm_core.imageinfo import read_image_info
from gpm_core.report import write_report
from gpm_core.safety import check_image_size

PLUG_IN_PROC = "plug-in-gpm-contact-sheet"
PLUG_IN_BINARY = "gpm-contact-sheet"
REPORT_NAME = "gpm-contact-sheet-report.csv"
GAP, MARGIN, LABEL_H, FONT_PX = 16, 32, 28, 14


def label_text(name, cell_width):
    """画像の下に書く名前。見えない文字を除き、マスの幅に合わせて切る。"""
    text = "".join(ch for ch in name if ch.isprintable())
    limit = max(4, cell_width // 9)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def place(sheet, src, x, y, cell, labels):
    img, info = gimp_io.open_checked(src)
    try:
        if info.format == "gif" and len(img.get_layers()) > 1:
            raise ValueError("アニメーションGIFは対象外です")
        gimp_io.apply_orientation(img)
        gimp_io.to_rgb(img)
        gimp_io.flatten_onto(img, "#FFFFFF")
        w, h = layout.fit_within(img.get_width(), img.get_height(), cell, cell, allow_upscale=False)
        gimp_io.scale_to(img, w, h)
        layer = Gimp.Layer.new_from_drawable(img.get_layers()[0], sheet)
    finally:
        img.delete()
    layer.set_name(src.name[:60])
    sheet.insert_layer(layer, None, 0)
    dx, dy = layout.center_offset(w, h, cell, cell)
    layer.set_offsets(x + dx, y + dy)
    if labels:
        text = Gimp.TextLayer.new(sheet, label_text(src.name, cell), Gimp.context_get_font(),
                                  FONT_PX, Gimp.Unit.pixel())
        sheet.insert_layer(text, None, 0)
        label = text.get_text()
        for _ in range(60):            # 実際の幅を測り、マスからはみ出す分だけ削る
            if text.get_width() <= cell or len(label) <= 2:
                break
            label = label.rstrip("…")[:-1] + "…"
            text.set_text(label)
        text.set_offsets(x + max(0, (cell - text.get_width()) // 2), y + cell + 6)
    return f"{info.width}x{info.height}"


def make_sheets(src_dir, dst_dir, columns, cell, per_page, labels, fmt):
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir)
    rows, saved = [], []
    usable = []
    for src in files:                  # 先に大きさだけ調べて、開けないものでマスを空けない
        try:
            info = read_image_info(src)
            check_image_size(info.width, info.height)
            usable.append(src)
        except Exception as e:
            rows.append([src.name, "NG", gimp_io.short_error(e)])
    files = usable
    if not files:
        raise ValueError("並べられる画像がありません")
    pages = layout.paginate(files, per_page)
    for p, page in enumerate(pages, start=1):
        grid = layout.grid_layout(len(page), columns, cell, cell, GAP, MARGIN,
                                  LABEL_H if labels else 0)
        sheet = Gimp.Image.new(grid.sheet_width, grid.sheet_height, Gimp.ImageBaseType.RGB)
        try:
            bg = Gimp.Layer.new(sheet, "背景", grid.sheet_width, grid.sheet_height,
                                Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
            sheet.insert_layer(bg, None, 0)
            Gimp.context_push()
            try:
                Gimp.context_set_foreground(Gegl.Color.new("#202020"))
                Gimp.context_set_background(Gegl.Color.new("#FFFFFF"))
                Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
                bg.fill(Gimp.FillType.BACKGROUND)
                for i, (src, (x, y)) in enumerate(zip(page, grid.cells)):
                    gimp_io.progress(i, len(page), f"コンタクトシート {p}/{len(pages)}: {src.name}")
                    try:
                        rows.append([src.name, "OK", f"{p}ページ目", place(sheet, src, x, y, cell, labels)])
                    except Exception as e:
                        rows.append([src.name, "NG", gimp_io.short_error(e)])
            finally:
                Gimp.context_pop()
            sheet.flatten()
            gimp_io.strip_metadata(sheet)
            out = export.reserve_output(dst_dir, f"contact-sheet-{p:02d}{export.FORMAT_EXT[fmt]}")
            try:
                gimp_io.export_image(sheet, out, fmt, 90)
            except Exception:
                export.release_output(out)
                raise
            saved.append(out.name)
        finally:
            sheet.delete()
    rows += [[name, "飛ばした", reason] for name, reason in skipped]
    report = export.reserve_output(dst_dir, REPORT_NAME)
    write_report(report, ["ファイル", "結果", "ページ／理由", "元の大きさ"], rows)
    return saved, report


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "コンタクトシート",
                                   ["input-folder", "output-folder", "columns", "cell-size",
                                    "per-page", "labels", "format"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        saved, report = make_sheets(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("columns"), config.get_property("cell-size"),
            config.get_property("per-page"), config.get_property("labels"),
            config.get_property("format"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"コンタクトシート：{len(saved)} 枚を保存しました（{', '.join(saved)}）。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class ContactSheet(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("コンタクトシート（画像の一覧を1枚に）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの画像を格子状に並べ、一覧の画像を作ります",
                                    "元の画像は変えません。メタデータは書き出しません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力とは別）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("columns", "列の数", None, 1, 12, 4, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("cell-size", "1マスの大きさ(px)", None, 64, 1024, 240,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("per-page", "1枚に並べる数", None, 1, 100, 20,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("labels", "ファイル名を書く", None, True,
                                       GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("png", 0, "PNG", "文字がにじまない")
        choice.add("jpeg", 1, "JPEG", "ファイルが小さい")
        procedure.add_choice_argument("format", "保存の形式", None, choice, "png",
                                      GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ContactSheet.__gtype__, sys.argv)
