#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-9：遠近法に沿って貼る（Vanishing Point の代わり）

すること
- 選んだレイヤーの複製を、パスで打った 4 点（写真の中の壁・看板・画面などの四隅）に合わせて射影変換する
- 4 点は、打った順番に関係なく「左上・右上・右下・左下」に並べ直す
- 元のレイヤーは隠すだけ。結果は複製なので、やり直せる

決まり
- AI ではない。GIMP の Item.transform_perspective を使う（引数の順は 左上・右上・左下・右下）
- ねじれた四角・へこんだ四角・つぶれた四角・画像から遠い点は、変形の前に断る（T10）
- 変形の間だけ選択範囲を外して、終わったら戻す（選択範囲があると、その部分だけが切り取られて動くため）
- 外部ライブラリ・ネット・外部コマンド・一時ファイルは使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import annotate, gimp_io, perspective

PLUG_IN_PROC = "plug-in-gpm-perspective"
PLUG_IN_BINARY = "gpm-perspective"
FIELDS = ["hide-original"]


def four_points(image):
    paths = image.get_selected_paths()
    if not paths:
        raise ValueError("パスがありません。パスツールで、貼りたい場所の四隅に 4 点を打ってください")
    pts = []
    for sid in paths[0].get_strokes():
        _type, cps, _closed = paths[0].stroke_get_points(sid)
        pts += annotate.anchors(cps)
    return pts


def paste(image, layer, quad, hide):
    saved = None
    image.undo_group_start()
    try:
        if not Gimp.Selection.is_empty(image):
            saved = Gimp.Selection.save(image)
            Gimp.Selection.none(image)
        out = layer.copy()
        image.insert_layer(out, layer.get_parent(), image.get_item_position(layer))
        out.set_name(f"{layer.get_name()}（遠近法で貼り付け）")
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
            Gimp.context_set_transform_resize(Gimp.TransformResize.ADJUST)
            out = out.transform_perspective(*perspective.gimp_args(quad))
        finally:
            Gimp.context_pop()
        if hide:
            layer.set_visible(False)
        return out
    finally:
        if saved is not None:
            image.select_item(Gimp.ChannelOps.REPLACE, saved)
            image.remove_channel(saved)
        image.undo_group_end()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "遠近法に沿って貼る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group():
            raise ValueError("貼りたいレイヤーを 1 つだけ選んでください（グループは使えません）")
        layer = drawables[0]
        pts = four_points(image)
        quad = perspective.order_corners(pts)
        perspective.check_quad(quad, image.get_width(), image.get_height())   # 変形の前に確かめる
        out = paste(image, layer, quad, config.get_property("hide-original"))
        corners = "・".join(f"({x:g}, {y:g})" for x, y in quad)
        lines = [f"「{out.get_name()}」を足しました",
                 f"四隅（左上・右上・右下・左下）：{corners}",
                 "点の順番を並べ直しました" if list(pts) != quad else "点は打った順のまま使いました",
                 "元のレイヤーは隠しただけです" if config.get_property("hide-original") else "元のレイヤーはそのままです"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Layer, out))
    return rv


class Perspective(Gimp.PlugIn):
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
        procedure.set_menu_label("遠近法に沿って貼る...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("選んだレイヤーの複製を、パスで打った 4 点に合わせて変形します",
                                    "点の順番は問いません。元のレイヤーは隠すだけです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_boolean_argument("hide-original", "元のレイヤーを隠す", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "貼ったレイヤー", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Perspective.__gtype__, sys.argv)
