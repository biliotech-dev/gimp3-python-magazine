#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-13：プリント素材（方眼・マス目・原稿用紙風・罫線）を、mm で指定して作る

すること
- A4・B5・A3・B4 の新しい画像に、方眼・マス目・原稿用紙風・罫線のどれかを引く
- 長さは mm で決め、解像度（dpi）を画像に記録する。PDF にすると、紙の大きさのページになる
- 線は「白い紙」の上の別のレイヤーに引く（あとから文字を足しやすいように）
- 保存先を選ぶと、PDF か PNG を書き出す

セキュリティと決まり
- 数字はすべて範囲を決めて受け取る。線の数にも上限をつける（重すぎる指定を止める。T03）
- 新しい画像を作るだけで、開いている画像は変えない
- 書き出しは保存先の直下に、上書きせずに書く。メタデータは入れない（T04・T05・T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import export, gimp_io, paper, text

PLUG_IN_PROC = "plug-in-gpm-print-paper"
PLUG_IN_BINARY = "gpm-print-paper"
KINDS = {"grid": "方眼", "masu": "マス目", "genkou": "原稿用紙風", "ruled": "罫線"}


def plan(kind, key, landscape, dpi, margin, step, line, bold_every):
    if kind == "grid":
        return paper.grid_sheet(key, landscape, dpi, margin, step, line, bold_every)
    if kind == "masu":
        return paper.masu_sheet(key, landscape, dpi, margin, step, line, True)
    if kind == "genkou":
        return paper.genkou_sheet(key, landscape, dpi, margin, line)
    if kind == "ruled":
        return paper.ruled_sheet(key, landscape, dpi, margin, step, line)
    raise ValueError(f"知らない種類です: {str(kind)[:20]}")


def fill_rects(img, layer, rects, color):
    """四角をすべて選択範囲に足してから、一度に塗る。"""
    W, H = img.get_width(), img.get_height()
    Gimp.Selection.none(img)
    n = 0
    for r in rects:
        c = paper.clip(r, W, H)
        if c is not None:
            img.select_rectangle(Gimp.ChannelOps.ADD, c.x, c.y, c.w, c.h)
            n += 1
    if n:
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            layer.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
    Gimp.Selection.none(img)
    return n


def make_sheet(sheet, dpi, color, title):
    img = Gimp.Image.new(sheet.width, sheet.height, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        img.set_resolution(dpi, dpi)            # これがないと、PDF のページの大きさが変わる
        img.set_unit(Gimp.Unit.mm())
        base = Gimp.Layer.new(img, "紙", sheet.width, sheet.height, Gimp.ImageType.RGB_IMAGE, 100,
                              Gimp.LayerMode.NORMAL)
        img.insert_layer(base, None, 0)
        base.fill(Gimp.FillType.WHITE)
        lines = Gimp.Layer.new(img, "線：" + title, sheet.width, sheet.height, Gimp.ImageType.RGBA_IMAGE,
                               100, Gimp.LayerMode.NORMAL)
        img.insert_layer(lines, None, 0)
        lines.fill(Gimp.FillType.TRANSPARENT)
        fill_rects(img, lines, sheet.thin + sheet.bold + sheet.dots, color)
        img.undo_enable()
        return img
    except Exception:
        img.delete()
        raise


def export_sheet(img, out_dir, stem, fmt):
    out_dir = export.check_out_dir(out_dir)
    out = export.reserve_output(out_dir, export.output_name(Path(stem), fmt))
    dup = gimp_io.visible_copy(img, fmt)         # 1枚にまとめたコピー（メタデータなし）
    try:
        if fmt == "pdf":
            gimp_io.export_pdf(dup, out)
        else:
            gimp_io.export_image(dup, out, fmt)
    except Exception:
        export.release_output(out)
        raise
    finally:
        dup.delete()
    return out


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "プリント素材",
                                   ["kind", "paper", "orientation", "dpi", "step-mm", "line-mm",
                                    "bold-every", "margin-mm", "color", "format", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        kind, key = config.get_property("kind"), config.get_property("paper")
        landscape = config.get_property("orientation") == "landscape"
        dpi = paper.check_dpi(config.get_property("dpi"))
        step = paper.check_mm("マスの大きさ", config.get_property("step-mm"), 3, 30)
        line = paper.check_mm("線の太さ", config.get_property("line-mm"), 0.1, 2)
        margin = paper.check_mm("余白", config.get_property("margin-mm"), 5, 40)
        color = text.check_color(config.get_property("color"))
        sheet = plan(kind, key, landscape, dpi, margin, step, line, config.get_property("bold-every"))
        img = make_sheet(sheet, dpi, color, KINDS[kind])
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        out = None
        if out_dir is not None:
            stem = f"print-{kind}-{key}" + ("-yoko" if landscape else "")
            out = export_sheet(img, out_dir, stem, config.get_property("format"))
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    Gimp.message(f"{KINDS[kind]}（{sheet.columns}×{sheet.rows}）を作りました" + (f"：{out.name}" if out else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    return rv


class PrintPaper(Gimp.PlugIn):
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
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_IMAGE)
        procedure.set_menu_label("プリント素材（方眼・マス目・原稿用紙）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("方眼・マス目・原稿用紙風・罫線の画像を、mm で指定して作ります",
                                    "解像度を画像に記録するので、PDF にすると用紙の大きさのページになります。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        kind = Gimp.Choice.new()
        for i, (k, label) in enumerate(KINDS.items()):
            kind.add(k, i, label, "")
        procedure.add_choice_argument("kind", "種類", None, kind, "grid", GObject.ParamFlags.READWRITE)
        sizes = Gimp.Choice.new()
        for i, k in enumerate(["a4", "b5", "a3", "b4"]):
            sizes.add(k, i, paper.PAPERS[k][0], "")
        procedure.add_choice_argument("paper", "用紙", None, sizes, "a4", GObject.ParamFlags.READWRITE)
        ori = Gimp.Choice.new()
        ori.add("portrait", 0, "縦", "")
        ori.add("landscape", 1, "横", "")
        procedure.add_choice_argument("orientation", "向き", None, ori, "portrait", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("dpi", "解像度（dpi）", None, paper.MIN_DPI, paper.MAX_DPI, 300,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("step-mm", "マス・行の大きさ（mm。原稿用紙では使わない）", None,
                                      3.0, 30.0, 5.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("line-mm", "線の太さ（mm）", None, 0.1, 2.0, 0.2,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("bold-every", "方眼で、何本ごとに太くするか（0 で外枠だけ）", None, 0, 10, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("margin-mm", "余白（mm）", None, 5.0, 40.0, 10.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "線の色（#RRGGBB）", None, "#7F9FCF",
                                      GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("pdf", 0, "PDF", "")
        fmt.add("png", 1, "PNG", "")
        procedure.add_choice_argument("format", "書き出す形式", None, fmt, "pdf", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先（空なら書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(PrintPaper.__gtype__, sys.argv)
