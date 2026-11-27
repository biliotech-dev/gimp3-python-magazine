#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-48：服のサイズ表と採寸図を、新しい画像で作る

すること
- 表のファイル（CSV。1 行目は「サイズ,着丈,身幅,…」）を読み、Tシャツかパンツの採寸図に、選んだサイズの寸法を書く
- 図の下に、全部のサイズの表を描く（選んだサイズの行は色をつける）。列の幅は、文字を測ってから決める
- 最初は「見るだけ」：何も描かずに、読んだ表と図に書く寸法の一覧を返す

セキュリティと決まり
- 表のファイルは UTF-8 だけ（BOM つきも可）・64KB・20 サイズまで。数は 1〜300cm で、nan や 1e3 は断る
- 書き出すときは、保存先のフォルダの直下に別の名前で保存する（同じ名前があれば「名前 (2).png」）。上書きしない（T05）
- 図は形の見本で、長さの比は実物と同じではない（画像にもそう書く）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, sizechart as S, text
from gpm_core.safety import chosen_base

PLUG_IN_PROC = "plug-in-gpm-sizechart"
PLUG_IN_BINARY = "gpm-sizechart"
FIELDS = ["table-file", "garment", "size", "output-folder", "name", "mode", "font"]
FONT = "Noto Sans CJK JP Regular"
DIM = "#1565c0"


def fill(img, layer, color):
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()
    Gimp.Selection.none(img)


def poly(img, layer, pts, color):
    img.select_polygon(Gimp.ChannelOps.REPLACE, [float(v) for p in pts for v in p])
    fill(img, layer, color)


def arrow(img, layer, x1, y1, x2, y2, t=3, head=16):
    """両はしに矢じりのある寸法の線。"""
    dx, dy = x2 - x1, y2 - y1
    n = (dx * dx + dy * dy) ** 0.5
    ux, uy = dx / n, dy / n
    px, py = -uy * t / 2, ux * t / 2
    poly(img, layer, [(x1 + px, y1 + py), (x2 + px, y2 + py), (x2 - px, y2 - py), (x1 - px, y1 - py)], DIM)
    for (ex, ey, s) in ((x1, y1, 1), (x2, y2, -1)):
        bx, by = ex + ux * head * s, ey + uy * head * s
        poly(img, layer, [(ex, ey), (bx - uy * head / 2.5, by + ux * head / 2.5), (bx + uy * head / 2.5, by - ux * head / 2.5)], DIM)


def put_text(img, s, font, size, x, y, color="#222222", anchor="left"):
    t = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(S.label_x(x, t.get_width(), anchor), y)
    return t


def width_of(s, font, size):
    return Gimp.text_get_extents_font(s, float(size), font)[1]


def draw(table, size, font):
    g = S.GARMENTS[table.garment]
    W, H, top = S.canvas_size(table)
    grid = S.cells(table)
    cols = S.table_columns([max(width_of(r[i], font, 28) for r in grid) for i in range(len(grid[0]))])
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "紙", 0, 0, W, H, "#ffffff")
    ox, oy = (W - g.box[0]) // 2, S.TITLE_H
    art = Gimp.Layer.new(img, "採寸図", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(art, None, 0)
    shape = [(x + ox, y + oy) for x, y in g.shape]
    poly(img, art, shape, "#555555")
    img.select_polygon(Gimp.ChannelOps.REPLACE, [float(v) for p in shape for v in p])
    Gimp.Selection.shrink(img, 4)
    fill(img, art, "#eeeeee")
    put_text(img, f"{g.label}のサイズ表（単位：cm）・図は {size} サイズ", font, 40, S.MARGIN, 36)
    for d, label in S.drawn_dims(table, size):
        x1, y1, x2, y2 = d.line
        arrow(img, art, x1 + ox, y1 + oy, x2 + ox, y2 + oy)
        lx, ly, anchor = d.label
        t = put_text(img, label, font, 28, lx + ox, ly + oy, DIM, anchor)
        bx, by = t.get_offsets()[1:]
        gimp_io.add_rect_layer(img, None, "文字の下地", bx - 6, by, t.get_width() + 12, t.get_height(), "#ffffff",
                               position=1)
    for r, row in enumerate(grid):
        y = top + r * S.ROW_H
        bg = "#333333" if r == 0 else ("#fff3c4" if row[0] == size else ("#f7f7f7" if r % 2 else "#ffffff"))
        x0, x1 = cols[0][0], cols[-1][0] + cols[-1][1]
        gimp_io.add_rect_layer(img, None, "行", x0, y, x1 - x0, S.ROW_H, bg)
        gimp_io.add_rect_layer(img, None, "線", x0, y + S.ROW_H - 1, x1 - x0, 1, "#cccccc")
        for (cx, cw), s in zip(cols, row):
            put_text(img, s, font, 28, cx + cw // 2, y + 12, "#ffffff" if r == 0 else "#222222", "center")
    put_text(img, "図は形の見本です。線の長さの比は、実物と同じではありません。", font, 22, S.MARGIN, H - 70, "#666666")
    img.flatten()
    return img


def run_sizechart(table_file, key, size_name, out_dir, name, mode, font_name):
    if mode not in S.MODES:
        raise S.SizeChartError("選び方がちがいます")
    if table_file is None:
        raise S.SizeChartError("表のファイルを選んでください")
    if table_file.is_symlink() or not table_file.is_file():
        raise S.SizeChartError("表のファイルが見つかりません（リンクは使えません）")
    with open(table_file, "rb") as f:
        data = f.read(S.MAX_BYTES + 1)
    table = S.parse_table(S.decode(data), key)
    size = S.pick_size(table, size_name)
    plan = S.describe(table, size)
    name = text.check_user_text("保存する名前", name, 60)
    if mode == "preview":
        return None, None, plan
    if out_dir is None:
        raise S.SizeChartError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    font = Gimp.Font.get_by_name(text.check_font_name("書体", font_name))
    if font is None:
        raise S.SizeChartError(f"書体「{font_name}」が見つかりません")
    img = draw(table, size, font)
    target = export.reserve_output(dst, f"{name}.png")
    try:
        gimp_io.export_image(img, target, "png")
    except Exception:
        export.release_output(target)
        img.delete()
        raise
    return img, target, plan + [f"→ {target.name}（{img.get_width()}×{img.get_height()}px）"]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "服のサイズ表と採寸図", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        img, target, plan = run_sizechart(gimp_io.gfile_to_path(g("table-file")), g("garment"), g("size"),
                                          gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"), g("font"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if img is None:
        Gimp.message("見るだけ（何も描いていません）：\n" + "\n".join(plan))
    else:
        Gimp.message(f"サイズ表を書き出しました：{target.name}")
        if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
            Gimp.Display.new(img)
        else:
            img.delete()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, target.name if target else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, plan))
    return rv


class SizeChart(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("服のサイズ表と採寸図を作る...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("CSV のサイズ表から、採寸図（Tシャツ・パンツ）と表を並べた画像を作ります",
                                    "最初は見るだけです。書き出すときは別の名前で保存し、上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("table-file", "サイズ表のファイル（CSV・UTF-8）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        kind = Gimp.Choice.new()
        for i, (k, gm) in enumerate(S.GARMENTS.items()):
            kind.add(k, i, gm.label, "")
        procedure.add_choice_argument("garment", "服の種類", None, kind, "tshirt", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("size", "図に書くサイズ（空なら真ん中のサイズ）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("name", "保存する名前（.png がつく）", None, "サイズ表", GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(S.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font", "書体の名前", None, FONT, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("file", "書き出したファイルの名前（見るだけでは空）", None, "",
                                          GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("plan", "読んだ表と、図に書く寸法", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(SizeChart.__gtype__, sys.argv)
