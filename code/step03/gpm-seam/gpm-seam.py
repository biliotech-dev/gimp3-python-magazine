#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-6：コンテンツに応じて縮める（シーム・カービング）

すること
- 見えている状態のコピーから、目立たない縦（横）の筋を 1 本ずつ抜いて、幅（高さ）を縮める
- 選択範囲があれば、そこを「守るところ」にする（人や商品が細くならないように）
- 結果は新しい画像として開く。元の画像は変えない

決まり
- AI ではない手元の計算。外部ライブラリ・ネット・外部コマンドは使わない（DESIGN.md 7.1 の AI の決まりの外）
- 縮めるだけ（広げない）。半分まで。計算の量に上限（T10）。一時ファイルは作らない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, seam

PLUG_IN_PROC = "plug-in-gpm-seam"
PLUG_IN_BINARY = "gpm-seam"
FIELDS = ["width", "height", "protect-selection"]
FMT = "R'G'B'A u8"


def read_visible(image):
    """見えている状態を 1 枚にした画素（画像の大きさ）。"""
    dup = gimp_io.visible_copy(image, "png")
    try:
        layer = dup.get_layers()[0]
        layer.resize_to_image_size()
        w, h = dup.get_width(), dup.get_height()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        dup.delete()


def read_selection(image):
    """選択範囲（0〜255）。なければ None。"""
    if Gimp.Selection.is_empty(image):
        return None
    w, h = image.get_width(), image.get_height()
    buf = image.get_selection().get_buffer()
    return bytes(buf.get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))


def new_image(data, w, h, name):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    layer.update(0, 0, w, h)
    return img


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "コンテンツに応じて縮める", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        w, h = image.get_width(), image.get_height()
        new_w, new_h = g("width"), g("height")
        cols, rows = seam.plan(w, h, new_w, new_h)          # 読む前に、大きさと計算の量を確かめる
        if cols == rows == 0:
            raise ValueError("いまと同じ大きさです")
        protect = read_selection(image) if g("protect-selection") else None
        out = seam.carve(read_visible(image), w, h, new_w, new_h, protect)
        result = new_image(out, new_w, new_h, "縮めた画像")
        if run_mode == Gimp.RunMode.INTERACTIVE:
            Gimp.Display.new(result)
        lines = [f"{w}×{h} から {new_w}×{new_h} に縮めた新しい画像を作りました（縦の筋 {cols} 本・横の筋 {rows} 本）",
                 "守るところ：選択範囲" if protect is not None else "守るところ：なし（選択範囲がないか、使わない設定）",
                 "元の画像は変えていません"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, result))
    return rv


class Seam(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE
                                       | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("RGB*, GRAY*")
        procedure.set_menu_label("コンテンツに応じて縮める...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("目立たない筋を抜いて縮めた、新しい画像を作ります",
                                    "選択範囲を守るところにできます。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("width", "新しい幅（px）", None, 1, 30000, 800, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("height", "新しい高さ（px）", None, 1, 30000, 600, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("protect-selection", "選択範囲を守る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "縮めた画像", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Seam.__gtype__, sys.argv)
