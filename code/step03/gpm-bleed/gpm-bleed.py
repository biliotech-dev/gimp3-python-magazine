#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-53：塗り足しとトンボを付ける（できあがった絵から、入稿用の新しい画像を作る）

すること
- 開いている画像の見えている状態を「仕上がり」として、まわりに塗り足しを作った新しい画像にする
  （鏡うつし・端の色をのばす・1 色。絵そのものは拡大しない）
- その外の余白に、日本式のトンボ（内トンボ・外トンボ・センタートンボ）を、別のレイヤーで描く
- 仕上がりと塗り足しの線にガイドを引き、新しい画像に選んだ解像度を入れる
- 「作って書き出す」にすると、別の名前で PNG を書き出す（上書きしない）。メタデータは入れない

セキュリティと決まり
- 開いている画像は変えない。読むのは見えている状態の写し（T05）
- 書き出しは予約した名前だけ。できあがりの大きさは check_image_size に通す（T05）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import bleed as B, export, gimp_io, text
from gpm_core.safety import check_image_size, chosen_base

PROC = "plug-in-gpm-bleed"
PLUG_IN_BINARY = "gpm-bleed"
FIELDS = ["dpi", "bleed-mm", "fill", "fill-color", "marks", "output-folder", "name", "mode"]
FMT = "R'G'B'A u8"


def read_visible(image):
    w, h = image.get_width(), image.get_height()
    check_image_size(w, h)
    tmp = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    try:
        layer = Gimp.Layer.new_from_visible(image, tmp, "見えている状態")
        tmp.insert_layer(layer, None, 0)
        if not layer.has_alpha():
            layer.add_alpha()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        tmp.delete()


def rgba_of(color):
    c = text.check_color(color)
    return tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) + (255,)


def build(px, p, fill, color, marks):
    img = Gimp.Image.new(p.W, p.H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    img.set_resolution(p.dpi, p.dpi)
    paper = gimp_io.add_rect_layer(img, None, "紙", 0, 0, p.W, p.H, "#ffffff")
    bx, by, bw, bh = p.bleed_box
    art = Gimp.Layer.new(img, "絵（塗り足しつき）", bw, bh, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(art, None, 0)
    art.set_offsets(bx, by)
    buf = art.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, bw, bh), FMT, B.pad(px, p.w, p.h, p.b, fill, color))
    buf.flush()
    art.update(0, 0, bw, bh)
    if marks == "jp":
        lines = Gimp.Layer.new(img, "トンボ", p.W, p.H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        img.insert_layer(lines, None, 0)
        rects = B.mark_rects(p)
        for i, (x, y, w, h) in enumerate(rects):
            img.select_rectangle(Gimp.ChannelOps.REPLACE if i == 0 else Gimp.ChannelOps.ADD, x, y, w, h)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new("#000000"))
            lines.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        Gimp.Selection.none(img)
    tx, ty, tw, th = p.trim
    for x in (bx, tx, tx + tw, bx + bw):
        img.add_vguide(x)
    for y in (by, ty, ty + th, by + bh):
        img.add_hguide(y)
    img.undo_enable()
    return img


def make(image, dpi, bleed_mm, fill, color, marks, out_dir, name, mode):
    if mode not in B.MODES:
        raise B.BleedError("することの選び方がちがいます")
    if fill not in B.FILLS:
        raise B.BleedError("塗り足しの作り方の選び方がちがいます")
    color = rgba_of(color)
    name = text.check_user_text("保存する名前", name, 60)
    p = B.make_plan(image.get_width(), image.get_height(), dpi, bleed_mm, marks)
    out = B.describe(p, fill, marks)
    note = B.dpi_note(image.get_resolution()[1], p.dpi)
    if note:
        out.append(note)
    out.append("トンボは黒（RGB）で描きました。印刷所がレジストレーションの色を求めるときは、入稿の前に確かめてください"
               if marks == "jp" else "トンボは描いていません")
    if mode == "preview":
        return None, None, out
    if out_dir is None:
        raise B.BleedError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    img = build(read_visible(image), p, fill, color, marks)
    target = export.reserve_output(dst, f"{name}.png")
    flat = img.duplicate()
    try:
        flat.flatten()
        gimp_io.export_image(flat, target, "png")
    except Exception:
        export.release_output(target)
        img.delete()
        raise
    finally:
        flat.delete()
    return img, target, out + [f"→ {target.name}"]


def run(procedure, run_mode, image, drawables, config, data):
    interactive = run_mode == Gimp.RunMode.INTERACTIVE
    if interactive and not gimp_io.show_dialog(procedure, config, "塗り足しとトンボ", FIELDS, PLUG_IN_BINARY):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        img, target, out = make(image, g("dpi"), g("bleed-mm"), g("fill"), g("fill-color"), g("marks"),
                                gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    if img is not None:
        if interactive:
            Gimp.Display.new(img)
        else:
            img.delete()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, target.name if target else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Bleed(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("塗り足しとトンボを付ける...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しい画像を作って書き出すので「ファイル」
        procedure.set_documentation("開いている絵を仕上がりとして、塗り足しとトンボのついた新しい画像を作ります",
                                    "開いている画像は変えません。最初は見るだけです。書き出すときは別の名前で保存します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("dpi", "解像度（dpi。印刷所の指定）", None, B.DPI[0], B.DPI[1], B.DPI[2], rw)
        procedure.add_double_argument("bleed-mm", "塗り足し（mm）", None, B.BLEED_MM[0], B.BLEED_MM[1], B.BLEED_MM[2], rw)
        fill = Gimp.Choice.new()
        for i, (k, label) in enumerate(B.FILLS.items()):
            fill.add(k, i, label, "")
        procedure.add_choice_argument("fill", "塗り足しの作り方", None, fill, "mirror", rw)
        procedure.add_string_argument("fill-color", "1 色でぬるときの色（#RRGGBB）", None, "#FFFFFF", rw)
        marks = Gimp.Choice.new()
        for i, (k, label) in enumerate(B.MARKS.items()):
            marks.add(k, i, label, "")
        procedure.add_choice_argument("marks", "トンボ", None, marks, "jp", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("name", "保存する名前（.png がつく）", None, "入稿用", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(B.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出したファイルの名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Bleed.__gtype__, sys.argv)
