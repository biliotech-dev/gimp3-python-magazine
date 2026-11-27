#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-8：肌をなめらかに（ニューラルフィルターのうち、肌をスムーズに）

すること
- 選択範囲の中の「肌の色」のところだけ、大きなむらをならし、細かい模様（毛穴やきめ）は戻す（周波数分離）
- 結果は、元のレイヤーの上に足す新しいレイヤー。ならしたところはレイヤーマスクで白くなっている（筆で直せる）
- 元のレイヤーは変えない

決まり
- AI ではない手元の計算。外部ライブラリ・ネット・外部コマンドは使わない（DESIGN.md 7.1 の AI の決まりの外）
- 選択範囲がなければ断る（肌の色の壁や家具まで、ならさないため）
- 計算する範囲は 100 万画素まで（T10）。一時ファイルは作らない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, skin

PLUG_IN_PROC = "plug-in-gpm-skin"
PLUG_IN_BINARY = "gpm-skin"
FIELDS = ["detail", "smooth", "strength", "use-skin-color"]
FMT = "R'G'B'A u8"


def area(image, layer):
    """選択範囲を囲む四角と、レイヤーの重なり（画像の座標）。"""
    ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if not non_empty:
        raise ValueError("顔のまわりを選んでから使ってください（肌の色の壁や家具まで、ならさないため）")
    _ok, lx, ly = layer.get_offsets()
    x0, y0 = max(x1, lx), max(y1, ly)
    x3, y3 = min(x2, lx + layer.get_width()), min(y2, ly + layer.get_height())
    if x3 <= x0 or y3 <= y0:
        raise ValueError("選択範囲が、選んだレイヤーと重なっていません")
    return x0, y0, x3 - x0, y3 - y0, lx, ly


def add_result(image, layer, out, mask, x, y, w, h):
    res = Gimp.Layer.new(image, f"{layer.get_name()}（肌をなめらかに）", w, h, Gimp.ImageType.RGBA_IMAGE,
                         100, Gimp.LayerMode.NORMAL)
    image.insert_layer(res, layer.get_parent(), image.get_item_position(layer))
    res.set_offsets(x, y)
    buf = res.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, out)
    buf.flush()
    m = res.create_mask(Gimp.AddMaskType.BLACK)
    res.add_mask(m)
    mb = m.get_buffer()
    mb.set(Gegl.Rectangle.new(0, 0, w, h), "Y u8", bytes(255 if v else 0 for v in mask))
    mb.flush()
    res.update(0, 0, w, h)
    return res


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "肌をなめらかに", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group() \
                or isinstance(drawables[0], Gimp.TextLayer):
            raise ValueError("ふつうのレイヤーを 1 つだけ選んでください")
        layer = drawables[0]
        x, y, w, h, lx, ly = area(image, layer)
        skin.check(w, h, g("detail"), g("smooth"), g("strength"))        # 読む前に、大きさと設定を確かめる
        px = bytes(layer.get_buffer().get(Gegl.Rectangle.new(x - lx, y - ly, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        sel = bytes(image.get_selection().get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "Y u8",
                                                           Gegl.AbyssPolicy.NONE))
        mask = skin.skin_mask(px, w, h, sel, g("use-skin-color"))
        used = sum(1 for v in mask if v)
        if used == 0:
            raise ValueError("選んだ中に、肌の色のところが見つかりませんでした")
        out = skin.smooth(px, w, h, mask, g("detail"), g("smooth"), g("strength"))
        image.undo_group_start()
        try:
            res = add_result(image, layer, out, mask, x, y, w, h)
        finally:
            image.undo_group_end()
        lines = [f"「{res.get_name()}」を足しました（範囲 {w}×{h}、ならしたところ {used * 100 // (w * h)}%）",
                 "肌の色だけ" if g("use-skin-color") else "選択範囲の全部（肌の色で絞らない設定）",
                 "元のレイヤーは変えていません。ならしたところはレイヤーマスクで、筆で直せます"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Layer, res))
    return rv


class Skin(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("RGB*")
        procedure.set_menu_label("肌をなめらかに...")
        procedure.add_menu_path("<Image>/Filters/GPM")
        procedure.set_documentation("選択範囲の中の肌の色のところだけ、むらをならした新しいレイヤーを足します",
                                    "細かい模様（毛穴やきめ）は残します。元のレイヤーは変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("detail", "細かさ（px）", None, 1, 20, 3, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("smooth", "ならす広さ（px）", None, 2, 60, 10, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("strength", "強さ（0〜1）", None, 0.0, 1.0, 0.8, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("use-skin-color", "肌の色だけ", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足したレイヤー", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Skin.__gtype__, sys.argv)
