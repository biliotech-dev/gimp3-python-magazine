#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-6：段階フィルター・円形フィルター（空だけ暗く、周りだけ暗く）

すること
- 段階：画像の端（上など）でいちばん強く効き、決めた長さで少しずつ 0 になる調整を足す
- 円形：中心から離れるほど強く（または、中心ほど強く）効く調整を足す
- 調整は、パススルーの空のグループに「あとから変えられるフィルター」としてつける（ステップ1-19 と同じ形）。
  効く場所は、なめらかに変わる選択範囲（グラデーション）で決め、フィルターに覚えさせる

セキュリティと決まり
- 画素そのものは変えない。グループを消せば元どおり（T05）
- 調整の種類は表にあるものだけ。位置・長さ・半径は % の範囲を確かめてから使う
- 選択範囲は作業のあいだだけ使い、終わったら元の選択範囲に戻す。作業用のチャンネルは残さない
- ファイルは書かない。ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import adjust, gimp_io, gradfilter

PLUG_IN_PROC = "plug-in-gpm-gradfilter"
PLUG_IN_BINARY = "gpm-gradfilter"


def gradient_channel(img, shape, edge, length, cx, cy, radius, inside):
    """効き方（白＝いちばん強い、黒＝効かない）を、なめらかに塗ったチャンネルを作る。"""
    W, H = img.get_width(), img.get_height()
    ch = Gimp.Channel.new(img, "GPM 作業用", W, H, 100.0, Gegl.Color.new("#000000"))
    img.insert_channel(ch, None, 0)
    if shape == "linear":
        x1, y1, x2, y2 = gradfilter.linear_points(W, H, edge, length)
        start, end, kind = "#FFFFFF", "#000000", Gimp.GradientType.LINEAR
    else:
        x1, y1, x2, y2 = gradfilter.radial_points(W, H, cx, cy, radius)
        start, end = ("#FFFFFF", "#000000") if inside else ("#000000", "#FFFFFF")
        kind = Gimp.GradientType.RADIAL
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(start))
        Gimp.context_set_background(Gegl.Color.new(end))
        Gimp.context_set_gradient_fg_bg_rgb()
        ch.edit_gradient_fill(kind, 0.0, False, 1, 0.0, False, x1, y1, x2, y2)
    finally:
        Gimp.context_pop()
    return ch


def add_gradfilter(img, target, shape, kind, strength, edge, length, cx, cy, radius, inside):
    gradfilter.check_kind(kind, strength)
    name = gradfilter.layer_name(shape, kind, strength, edge, length, radius, inside)   # 形と値も、ここで確かめる
    if shape == "linear":
        gradfilter.linear_points(img.get_width(), img.get_height(), edge, length)
    else:
        gradfilter.radial_points(img.get_width(), img.get_height(), cx, cy, radius)
    img.undo_group_start()
    saved = None if Gimp.Selection.is_empty(img) else Gimp.Selection.save(img)    # 元の選択範囲を覚えておく
    ch = None
    try:
        parent = target.get_parent() if target else None
        items = parent.get_children() if parent else img.get_layers()
        pos = items.index(target) if target in items else 0
        group = Gimp.GroupLayer.new(img, name)
        img.insert_layer(group, parent, pos)
        group.set_mode(Gimp.LayerMode.PASS_THROUGH)       # ふつう（NORMAL）のままだと、下に効かない
        Gimp.Selection.none(img)       # 元の選択範囲があると、グラデーションもその中にしか塗られない
        ch = gradient_channel(img, shape, edge, length, cx, cy, radius, inside)
        img.select_item(Gimp.ChannelOps.REPLACE, ch)     # なめらかな選択範囲。フィルターは、これを覚える
        op, params = adjust.preset_params(kind, strength)
        f = Gimp.DrawableFilter.new(group, op, name)
        cfg = f.get_config()
        for key, value in params:
            cfg.set_property(key, value)
        f.update()
        group.append_filter(f)
        return group
    finally:
        if saved is not None:
            img.select_item(Gimp.ChannelOps.REPLACE, saved)
            img.remove_channel(saved)
        else:
            Gimp.Selection.none(img)
        if ch is not None:
            img.remove_channel(ch)
        img.undo_group_end()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "段階・円形フィルター",
                                   ["shape", "kind", "strength", "edge", "length", "center-x", "center-y",
                                    "radius", "inside"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    target = drawables[0] if len(drawables) == 1 and isinstance(drawables[0], Gimp.Layer) else None
    try:
        group = add_gradfilter(image, target, config.get_property("shape"), config.get_property("kind"),
                               config.get_property("strength"), config.get_property("edge"),
                               config.get_property("length"), config.get_property("center-x"),
                               config.get_property("center-y"), config.get_property("radius"),
                               config.get_property("inside"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.displays_flush()
    Gimp.message(f"「{group.get_name()}」を足しました。画素そのものは変えていません")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, group))
    return rv


class GradFilter(Gimp.PlugIn):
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
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("段階・円形フィルター...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("端から少しずつ、または円の形で効く、あとから直せる調整を足します",
                                    "パススルーの空のグループに、効く場所を覚えたフィルターをつけます。画素そのものは変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        shape = Gimp.Choice.new()
        shape.add("linear", 0, "段階（端から少しずつ）", "")
        shape.add("radial", 1, "円形（中心からの距離で）", "")
        procedure.add_choice_argument("shape", "形", None, shape, "linear", GObject.ParamFlags.READWRITE)
        kind = Gimp.Choice.new()
        for i, k in enumerate(gradfilter.KINDS):
            kind.add(k, i, adjust.PRESETS[k][1], "")
        procedure.add_choice_argument("kind", "調整の種類", None, kind, "brightness", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("strength", "強さ（-100〜100）", None, -100, 100, -40,
                                   GObject.ParamFlags.READWRITE)
        edge = Gimp.Choice.new()
        for i, e in enumerate(gradfilter.EDGES):
            edge.add(e, i, gradfilter.EDGE_NAMES[e], "")
        procedure.add_choice_argument("edge", "段階：いちばん強く効く端", None, edge, "top",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("length", "段階：効く長さ（画像の %）", None, 5, 100, 50,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("center-x", "円形：中心の横の位置（%）", None, 0, 100, 50,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("center-y", "円形：中心の縦の位置（%）", None, 0, 100, 50,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("radius", "円形：半径（対角線の半分に対する %）", None, 5, 200, 100,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("inside", "円形：内側を強くする（オフなら外側）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("group", "足したグループ", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(GradFilter.__gtype__, sys.argv)
