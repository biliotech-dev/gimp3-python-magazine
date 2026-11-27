#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-21：塗りつぶしレイヤー（ベタ塗り・グラデーション・パターンのレイヤーを足す）

すること
- 「足す」：選んだレイヤーのすぐ上（選ばなければいちばん上）に、塗りつぶしレイヤーを足す
  - ベタ塗り：GIMP 3.2 のベクターレイヤーで作る。画像と同じ大きさの四角いパスを作り、
    その形を塗る（線はなし）。色は、あとから「色を変える」で変えられる
  - グラデーション：ふつうのレイヤーに、左から右へ、色1→色2 で塗る（画素になる）
  - パターン：ふつうのレイヤーに、GIMP に入っているパターンで塗る（画素になる）
    （3.2.8 の Python からは、ベクターレイヤーの塗りをパターンにする命令が見つからなかった）
- 「色を変える」：このプラグインで作ったベタ塗りの色を、色1 に変える
- 「画像に合わせる」：画像の大きさを変えたあと、ベタ塗りのパスを画像の四隅に合わせ直す
  （パスは画像の大きさについてこない。3.2.8 で確認）

セキュリティと決まり
- 元のレイヤーの画素は変えない。新しいレイヤーを足すだけ
- 色は #RRGGBB だけ。パターンは、GIMP に入っているものの名前だけ（ファイルの場所は受け取らない）
- このプラグインが作ったレイヤーには印（パラサイト gpm-fill-layer）をつけ、名前では見分けない
- 色の設定（描画色・背景色・パターン）は、終わったら元に戻す（context_push / pop）
- 変更は、元に戻す（undo）の1回分にまとめる（画面で戻せるかは未検証）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import fill, gimp_io
from gpm_core.text import check_color

PLUG_IN_PROC = "plug-in-gpm-fill-layer"
PLUG_IN_BINARY = "gpm-fill-layer"


def mark(layer, kind):
    layer.attach_parasite(Gimp.Parasite.new(fill.FILL_PARASITE, Gimp.PARASITE_PERSISTENT, kind.encode()))


def kind_of(layer):
    """このプラグインで作ったレイヤーなら、その種類。違えば None。"""
    p = layer.get_parasite(fill.FILL_PARASITE) if fill.FILL_PARASITE in layer.get_parasite_list() else None
    return bytes(p.get_data()).decode("ascii", "replace") if p else None


def place(img, drawables):
    """足す場所（親と位置）。選んだレイヤーのすぐ上。"""
    if drawables:
        target = drawables[0]
        parent = target.get_parent()
        items = parent.get_children() if parent else img.get_layers()
        return parent, items.index(target)
    return None, 0


def rect_path(img, name):
    path = Gimp.Path.new(img, name)
    img.insert_path(path, None, 0)
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER,
                                fill.rect_points(img.get_width(), img.get_height()), True)
    return path


def add_solid(img, parent, pos, color):
    name = fill.solid_name(color)
    Gimp.context_push()
    try:
        Gimp.context_set_background(Gegl.Color.new(color))   # 新しいベクターレイヤーの塗りは背景色になる（3.2.8 で確認）
        layer = Gimp.VectorLayer.new(img, rect_path(img, name))
    finally:
        Gimp.context_pop()
    img.insert_layer(layer, parent, pos)
    layer.set_enable_stroke(False)
    layer.set_fill_color(Gegl.Color.new(color))
    layer.set_name(name)
    mark(layer, "solid")
    return layer


def new_pixel_layer(img, parent, pos, name):
    layer = Gimp.Layer.new(img, name, img.get_width(), img.get_height(),
                           Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, parent, pos)
    return layer


def add_gradient(img, parent, pos, color1, color2):
    layer = new_pixel_layer(img, parent, pos, fill.gradient_name(color1, color2))
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color1))
        Gimp.context_set_background(Gegl.Color.new(color2))
        Gimp.context_set_gradient_fg_bg_rgb()
        layer.edit_gradient_fill(Gimp.GradientType.LINEAR, 0.0, False, 1, 0.0, True,
                                 0.0, 0.0, float(img.get_width() - 1), 0.0)
    finally:
        Gimp.context_pop()
    mark(layer, "gradient")
    return layer


def add_pattern(img, parent, pos, pattern_name):
    names = [p.get_name() for p in Gimp.patterns_get_list("")]
    fill.check_pattern_name(pattern_name, names)
    layer = new_pixel_layer(img, parent, pos, fill.pattern_name(pattern_name))
    Gimp.context_push()
    try:
        Gimp.context_set_pattern(Gimp.Pattern.get_by_name(pattern_name))
        layer.edit_fill(Gimp.FillType.PATTERN)
    finally:
        Gimp.context_pop()
    mark(layer, "pattern")
    return layer


def our_solid(drawables):
    if len(drawables) != 1:
        raise ValueError("ベタ塗りのレイヤーを1つだけ選んでください")
    layer = drawables[0]
    kind = kind_of(layer)
    if kind is None:
        raise ValueError("このプラグインで作った塗りつぶしレイヤーではありません")
    if kind != "solid" or not isinstance(layer, Gimp.VectorLayer):
        raise ValueError("色を変えられるのはベタ塗りだけです（グラデーションとパターンは画素なので、作り直してください）")
    if layer.get_path() is None:
        raise ValueError("このベタ塗りのパスが消されています。新しく足し直してください")
    return layer


def recolor(layer, color):
    layer.set_fill_color(Gegl.Color.new(color))
    layer.set_name(fill.solid_name(color))


def fit(img, layer):
    path = layer.get_path()
    for s in path.get_strokes():
        path.remove_stroke(s)
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER,
                                fill.rect_points(img.get_width(), img.get_height()), True)
    layer.refresh()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "塗りつぶしレイヤー",
                                   ["action", "kind", "color1", "color2", "pattern"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    action = config.get_property("action")
    image.undo_group_start()
    try:
        color1 = check_color(config.get_property("color1"))
        if action == "add":
            kind = fill.check_kind(config.get_property("kind"))
            if len(drawables) > 1:
                raise ValueError("足す場所のレイヤーは1つだけ選んでください")
            parent, pos = place(image, drawables)
            if kind == "solid":
                layer = add_solid(image, parent, pos, color1)
            elif kind == "gradient":
                layer = add_gradient(image, parent, pos, color1, check_color(config.get_property("color2")))
            else:
                layer = add_pattern(image, parent, pos, config.get_property("pattern"))
            msg = f"「{layer.get_name()}」を足しました。元のレイヤーの画素は変えていません"
        elif action == "recolor":
            layer = our_solid(drawables)
            recolor(layer, color1)
            msg = f"色を {color1.upper()} に変えました"
        else:
            layer = our_solid(drawables)
            fit(image, layer)
            msg = "ベタ塗りを、画像の大きさに合わせ直しました"
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    finally:
        image.undo_group_end()
    Gimp.displays_flush()
    Gimp.message(msg)
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, layer))
    return rv


class FillLayer(Gimp.PlugIn):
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
        procedure.set_menu_label("塗りつぶしレイヤー...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("ベタ塗り・グラデーション・パターンのレイヤーを足します",
                                    "ベタ塗りは GIMP 3.2 のベクターレイヤーで作り、あとから色を変えられます。元の画素は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        action = Gimp.Choice.new()
        action.add("add", 0, "足す", "")
        action.add("recolor", 1, "色を変える（ベタ塗り）", "")
        action.add("fit", 2, "画像に合わせる（ベタ塗り）", "")
        procedure.add_choice_argument("action", "すること", None, action, "add", GObject.ParamFlags.READWRITE)
        kind = Gimp.Choice.new()
        kind.add("solid", 0, "ベタ塗り", "")
        kind.add("gradient", 1, "グラデーション（左→右）", "")
        kind.add("pattern", 2, "パターン", "")
        procedure.add_choice_argument("kind", "塗りの種類", None, kind, "solid", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color1", "色1（#RRGGBB）", None, "#3366CC", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color2", "色2（グラデーションの右端）", None, "#FFFFFF", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("pattern", "パターンの名前", None, "Blue Grid", GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "レイヤー", "足した・変えたレイヤー", False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FillLayer.__gtype__, sys.argv)
