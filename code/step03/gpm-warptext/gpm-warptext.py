#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-21：ワープテキスト（Photoshop の「ワープテキスト」の代わり）

すること
- 選んだ文字レイヤーの形（パス）を、アーチ・円弧・旗・ふくらみ のどれかで曲げて、新しいレイヤーに文字の色で塗る
- 元の文字レイヤーは残す（目のマークだけ外せる）。あとから文字を直したら、もう一度かける

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンド・ファイルは使わない
- 使っていた選択範囲は、終わったら元に戻す。途中で作ったパスは消す
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, safety, warptext

PLUG_IN_PROC = "plug-in-gpm-warptext"
PLUG_IN_BINARY = "gpm-warptext"
FIELDS = ["style", "bend", "hide-original"]
MAX_PIXELS = 25_000_000


def read_strokes(path):
    out = []
    for sid in path.get_strokes():
        kind, flat, closed = path.stroke_get_points(sid)
        if kind != Gimp.PathStrokeType.BEZIER:
            continue
        out.append((warptext.triplets(flat), closed))
    return out


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ワープテキスト", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.TextLayer):
            raise ValueError("曲げたい文字レイヤーを 1 つだけ選んでください")
        src = drawables[0]
        style, bend = g("style"), g("bend")
        shape = Gimp.Path.new_from_text_layer(image, src)          # 文字の形（画像の上の位置）
        strokes, box, new_box = warptext.warp_strokes(read_strokes(shape), style, bend)
        x0, y0 = int(new_box[0]) - 2, int(new_box[1]) - 2
        w, h = int(new_box[2] - x0) + 3, int(new_box[3] - y0) + 3
        if w * h > MAX_PIXELS:
            raise ValueError(f"曲げたあとの大きさが大きすぎます（{w}×{h}。2,500 万画素まで）")
        color = src.get_color()
        image.undo_group_start()
        Gimp.context_push()
        saved = None
        try:
            if not Gimp.Selection.is_empty(image):
                saved = Gimp.Selection.save(image)                   # 使っていた選択範囲をとっておく
            warped = Gimp.Path.new(image, "GPM ワープ（作業用）")
            for trips, closed in strokes:
                warped.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, warptext.flatten(trips), closed)
            image.insert_path(warped, None, 0)
            Gimp.context_set_antialias(True)
            image.select_item(Gimp.ChannelOps.REPLACE, warped)
            name = safety.clean_text(src.get_name(), "?")[:40]
            out = Gimp.Layer.new(image, f"{name}（{warptext.LABELS[style]}）", w, h, Gimp.ImageType.RGBA_IMAGE, 100.0,
                                 Gimp.LayerMode.NORMAL)
            image.insert_layer(out, src.get_parent(), image.get_item_position(src))   # 文字レイヤーのすぐ上
            out.set_offsets(x0, y0)
            Gimp.context_set_foreground(color)
            out.edit_fill(Gimp.FillType.FOREGROUND)
            image.remove_path(warped)                                # 作業用のパスは消す
            if g("hide-original"):
                src.set_visible(False)
        finally:
            if saved is not None:                                    # 選択範囲を元に戻す
                image.select_item(Gimp.ChannelOps.REPLACE, saved)
                image.remove_channel(saved)
            else:
                Gimp.Selection.none(image)
            Gimp.context_pop()
            image.undo_group_end()
        lines = [f"「{name}」を{warptext.describe(style, bend)}にして、すぐ上に新しいレイヤーを足しました",
                 f"大きさ：{int(box[2] - box[0])}×{int(box[3] - box[1])} → {w}×{h}",
                 "元の文字レイヤーは、目のマークを外しただけです（文字は直せます）" if g("hide-original")
                 else "元の文字レイヤーは、そのまま残しています"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class WarpText(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("*")
        procedure.set_menu_label("ワープテキスト...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("文字レイヤーを、アーチ・円弧・旗・ふくらみの形に曲げて、上に新しいレイヤーを足します",
                                    "元の文字レイヤーは残します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        choice = Gimp.Choice.new()
        for i, k in enumerate(warptext.STYLES):
            choice.add(k, i, warptext.LABELS[k], "")
        procedure.add_choice_argument("style", "形", None, choice, "arch", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("bend", "曲げる強さ（-100〜100）", None, -100, 100, 50, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("hide-original", "元の文字レイヤーの目のマークを外す", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(WarpText.__gtype__, sys.argv)
