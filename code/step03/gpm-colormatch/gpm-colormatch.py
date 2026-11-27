#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-10：カラーの適用（Match Color の代わり）

すること
- 選んだレイヤーの色を、参照のレイヤーの色あいに合わせた複製を、すぐ上に足す。元のレイヤーは変えない
- 合わせるのは L*a*b* の平均とばらつき（Reinhard ほか 2001 の色の移し替え）
- 選択範囲があれば、参照の色は選択範囲の中だけで数える（空や壁の色に引っぱられないため）
- 参照にレイヤーマスクがあれば、隠したところは数えない（マスクを不透明さに掛け合わせる）

決まり
- AI ではない手元の計算。外部ライブラリ・ネット・外部コマンド・一時ファイルは使わない（DESIGN.md 7.1 の AI の決まりの外）
- 合わせるレイヤーは 400 万画素まで（T10）。ばらつきの比は 0.25〜4 倍に抑える
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import colormatch, gimp_io

PLUG_IN_PROC = "plug-in-gpm-colormatch"
PLUG_IN_BINARY = "gpm-colormatch"
FIELDS = ["reference", "strength", "lightness", "use-selection"]
FMT = "R'G'B'A u8"


def read(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def selection_on(image, layer):
    """選択範囲（0〜255）を、レイヤーの位置と大きさで読む。選択範囲がなければ None。"""
    if Gimp.Selection.is_empty(image):
        return None
    _ok, x, y = layer.get_offsets()
    return bytes(image.get_selection().get_buffer().get(
        Gegl.Rectangle.new(x, y, layer.get_width(), layer.get_height()), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))


def layer_mask(layer):
    """レイヤーマスク（0〜255）を読む。マスクがないか、無効にしてあれば None。"""
    m = layer.get_mask()
    if m is None or not layer.get_apply_mask():
        return None
    return bytes(m.get_buffer().get(Gegl.Rectangle.new(0, 0, layer.get_width(), layer.get_height()), 1.0, "Y u8",
                                    Gegl.AbyssPolicy.NONE))


def is_plain(item):
    return isinstance(item, Gimp.Layer) and not item.is_group() and not isinstance(item, Gimp.TextLayer)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "カラーの適用", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not is_plain(drawables[0]):
            raise ValueError("色を合わせたいふつうのレイヤーを 1 つだけ選んでください")
        layer, ref = drawables[0], g("reference")
        if ref is None or not is_plain(ref):
            raise ValueError("参照にする、ふつうのレイヤーを選んでください")
        if ref == layer:
            raise ValueError("参照と、色を合わせるレイヤーが同じです")
        strength = colormatch.check_strength(g("strength"))
        colormatch.check_size(layer.get_width(), layer.get_height())      # 読む前に確かめる
        colormatch.check_size(ref.get_width(), ref.get_height())
        mask = selection_on(image, ref) if g("use-selection") else None
        src = read(layer)
        lm = layer_mask(ref)
        ref_px = colormatch.mask_alpha(read(ref), lm)      # マスクで隠したところは数えない
        coef = colormatch.plan(colormatch.stats(src), colormatch.stats(ref_px, mask))
        out = colormatch.apply(src, coef, strength, g("lightness"))
        image.undo_group_start()
        try:
            res = layer.copy()
            image.insert_layer(res, layer.get_parent(), image.get_item_position(layer))
            res.set_name(f"{layer.get_name()}（カラーの適用）")
            if not res.has_alpha():
                res.add_alpha()
            buf = res.get_buffer()
            buf.set(Gegl.Rectangle.new(0, 0, res.get_width(), res.get_height()), FMT, out)
            buf.flush()
            res.update(0, 0, res.get_width(), res.get_height())
        finally:
            image.undo_group_end()
        k = "・".join(f"{c[0]:.2f}" for c in coef)
        lines = [f"「{res.get_name()}」を足しました（参照「{ref.get_name()}」、強さ {strength:g}）",
                 "参照の色は、選択範囲の中だけで数えました" if mask is not None else "参照の色は、レイヤー全体で数えました",
                 *(["参照のレイヤーマスクで隠したところは数えませんでした"] if lm is not None else []),
                 f"ばらつきの比（L*・a*・b*）：{k}" + ("" if g("lightness") else "（明るさは変えない設定）"),
                 "元のレイヤーは変えていません"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Layer, res))
    return rv


class ColorMatch(Gimp.PlugIn):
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
        procedure.set_menu_label("カラーの適用...")
        procedure.add_menu_path("<Image>/Colors/GPM")
        procedure.set_documentation("選んだレイヤーの色を、参照のレイヤーの色あいに合わせた複製を足します",
                                    "選択範囲があれば、参照の色は選択範囲の中だけで数えます。元のレイヤーは変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_layer_argument("reference", "参照のレイヤー", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("strength", "強さ（0〜1）", None, 0.0, 1.0, 0.8, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("lightness", "明るさも合わせる", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("use-selection", "参照は選択範囲の中だけで数える", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足したレイヤー", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ColorMatch.__gtype__, sys.argv)
