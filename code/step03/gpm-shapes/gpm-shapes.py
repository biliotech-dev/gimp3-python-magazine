#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-23：シェイプ（Photoshop のシェイプツールの代わり）

すること
- 角丸長方形・星・多角形・矢印の形を数式でパスにし、GIMP 3.2 のベクターレイヤーにする
- 形を入れる四角は、選択範囲の外側の四角（なければ、画像の真ん中に半分の大きさ）
- 塗りの色と、線（太さ 0 なら線なし）を決める。あとから GIMP でパスを直せる

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンド・ファイル・API キーは使わない
- 元のレイヤーと選択範囲は変えない。レイヤーは足すだけ
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, shapes, text

PLUG_IN_PROC = "plug-in-gpm-shapes"
PLUG_IN_BINARY = "gpm-shapes"
FIELDS = ["shape", "points", "radius", "inner", "direction", "fill-color", "stroke-width", "stroke-color"]


def frame_box(image):
    _ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if nonempty:
        return (float(x1), float(y1), float(x2), float(y2)), "選択範囲の外側の四角"
    w, h = image.get_width(), image.get_height()
    return (w / 4, h / 4, w * 3 / 4, h * 3 / 4), "画像の真ん中（選択範囲がないので）"


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "シェイプ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        shape, n = g("shape"), g("points")
        fill = text.check_color(g("fill-color"))
        stroke_w = shapes.check_int("線の太さ", g("stroke-width"), 0, 100)
        stroke_c = text.check_color(g("stroke-color"))
        box, where = frame_box(image)
        trips = shapes.make(shape, box, n, g("radius"), g("inner"), g("direction"))
        label = shapes.describe(shape, box, n, g("direction"))
        image.undo_group_start()
        try:
            path = Gimp.Path.new(image, f"GPM {shapes.LABELS[shape]}")
            path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, shapes.flatten(trips), True)
            image.insert_path(path, None, 0)
            layer = Gimp.VectorLayer.new(image, path)
            layer.set_name(label)
            parent, pos = None, 0
            if len(drawables) == 1 and isinstance(drawables[0], Gimp.Layer):
                parent, pos = drawables[0].get_parent(), image.get_item_position(drawables[0])
            image.insert_layer(layer, parent, pos)                   # 選んだレイヤーのすぐ上
            layer.set_fill_color(Gegl.Color.new(fill))               # 色は insert_layer のあとで
            layer.set_enable_fill(True)
            if stroke_w > 0:
                layer.set_enable_stroke(True)
                layer.set_stroke_width(float(stroke_w))
                layer.set_stroke_color(Gegl.Color.new(stroke_c))
            else:
                layer.set_enable_stroke(False)                       # ベクターレイヤーは、何もしないと描画色の 6px の線がつく
            layer.refresh()
        finally:
            image.undo_group_end()
        lines = [f"{label}を、{where}に、ベクターレイヤーとして足しました",
                 f"塗り {fill}・" + (f"線 {stroke_w}px {stroke_c}" if stroke_w else "線なし"),
                 f"レイヤーの大きさ：{layer.get_width()}×{layer.get_height()}"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Shapes(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("シェイプ...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("角丸長方形・星・多角形・矢印を、ベクターレイヤーとして足します",
                                    "選択範囲の外側の四角に入れます。元のレイヤーと選択範囲は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        choice = Gimp.Choice.new()
        for i, k in enumerate(shapes.SHAPES):
            choice.add(k, i, shapes.LABELS[k], "")
        procedure.add_choice_argument("shape", "形", None, choice, "star", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("points", "星の先・多角形の角の数", None, shapes.MIN_POINTS, shapes.MAX_POINTS, 5,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("radius", "角の丸み（短い辺の %）", None, 0, 50, 20, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("inner", "星のへこみ（外の半径の %）", None, 10, 90, 38, GObject.ParamFlags.READWRITE)
        dchoice = Gimp.Choice.new()
        for i, k in enumerate(shapes.DIRECTIONS):
            dchoice.add(k, i, shapes.DIR_LABELS[k], "")
        procedure.add_choice_argument("direction", "矢印の向き", None, dchoice, "right", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("fill-color", "塗りの色（#RRGGBB）", None, "#e8a33d", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("stroke-width", "線の太さ（0 で線なし）", None, 0, 100, 0, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("stroke-color", "線の色（#RRGGBB）", None, "#222222", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Shapes.__gtype__, sys.argv)
