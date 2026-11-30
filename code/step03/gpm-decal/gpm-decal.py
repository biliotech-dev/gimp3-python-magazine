#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-33：面に貼る（Photoshop (beta) のモックアップの代わり。布のしわの陰影とゆがみを、上に置いた絵に乗せる）

すること
- 選んだ絵のレイヤーの下に見えている写真（Tシャツ・袋・紙など）の明るさから、陰影としわのゆがみを作る
- 「見るだけ」をオフにすると、陰影とゆがみを乗せた新しいレイヤーを絵の上に足し、元の絵は隠す（消さない）

決まり
- AI ではない。ネットにはつながない。外のライブラリは使わない（計算は core.decal）
- 陰影は、絵の場所の明るさの中央値で割った倍率にする（乗算で重ねたり、明るさをそのまま掛けたりしない）
- 元のレイヤーの画素は変えない。足すのはレイヤー 1 つ。既定は「見るだけ」
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import decal, gimp_io, safety

PROC = "plug-in-gpm-decal"
PLUG_IN_BINARY = "gpm-decal"
FIELDS = ["strength", "wrinkle", "smooth", "preview"]


def pick_art(image, drawables):
    layers = [d for d in drawables if isinstance(d, Gimp.Layer)] or list(image.get_selected_layers())
    if len(layers) != 1:
        raise ValueError("貼る絵のレイヤーを 1 つだけ選んでください")
    art = layers[0]
    if art.is_group() or art.get_parent() is not None:
        raise ValueError("グループと、グループの中のレイヤーは使えません。絵をグループの外に出してから使ってください")
    top = list(image.get_layers())
    if top.index(art) == len(top) - 1:
        raise ValueError("いちばん下のレイヤーです。写真の上に絵のレイヤーを置いてから使ってください")
    return art, top.index(art)


def region(image, art):
    ok, ox, oy = art.get_offsets()
    x0, y0 = max(ox, 0), max(oy, 0)
    x1, y1 = min(ox + art.get_width(), image.get_width()), min(oy + art.get_height(), image.get_height())
    decal.check_region(x1 - x0, y1 - y0)
    return ox, oy, x0, y0, x1 - x0, y1 - y0


def base_gray(image, index, x0, y0, w, h):
    """絵より下に見えている写真の明るさ（複製で、絵とその上を隠して平らにする）。"""
    dup = image.duplicate()
    try:
        for k, layer in enumerate(dup.get_layers()):
            if k <= index:
                layer.set_visible(False)
        gimp_io.flatten_onto(dup, "#FFFFFF")
        buf = dup.get_layers()[0].get_buffer()
        rgb = bytes(buf.get(Gegl.Rectangle.new(x0, y0, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
    finally:
        dup.delete()
    return decal.luma(rgb)


def surface(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "面に貼る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        art, index = pick_art(image, drawables)
        ox, oy, x0, y0, w, h = region(image, art)
        gray = decal.box_blur(base_gray(image, index, x0, y0, w, h), w, h, g("smooth"))
        factors = decal.shading(gray, g("strength") / 100)
        dx, dy = decal.shifts(gray, w, h, g("wrinkle"))
        name = safety.clean_text(art.get_name())[:40]
        lines = [f"絵「{name}」（{w}×{h}）に、下の写真の陰影（強さ {g('strength')}%）と、しわのゆがみ（最大 {g('wrinkle')} 画素）を乗せる",
                 f"陰影の倍率：いちばん暗いところ {min(factors):.2f}・いちばん明るいところ {max(factors):.2f}（写真の明るさの中央値で 1.00）"]
        if g("preview"):
            lines.insert(0, "まだ貼っていません（「見るだけ」をオフにすると、新しいレイヤーを足して、元の絵は隠します）")
        else:
            src = bytes(art.get_buffer().get(Gegl.Rectangle.new(x0 - ox, y0 - oy, w, h), 1.0, "R'G'B'A u8",
                                             Gegl.AbyssPolicy.NONE))
            out = decal.apply(src, w, h, factors, dx, dy)
            image.undo_group_start()
            try:
                layer = Gimp.Layer.new(image, f"{name}（面に貼った）", w, h, Gimp.ImageType.RGBA_IMAGE, 100.0,
                                       Gimp.LayerMode.NORMAL)
                image.insert_layer(layer, None, index)
                layer.set_offsets(x0, y0)
                buf = layer.get_buffer()
                buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", bytes(out))
                buf.flush()
                layer.update(0, 0, w, h)
                art.set_visible(False)
            finally:
                image.undo_group_end()
            lines.insert(0, f"「{name}（面に貼った）」のレイヤーを足し、元の「{name}」は隠しました（消していません）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Decal(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, surface, None)
        procedure.set_image_types("RGB*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("面に貼る...")
        procedure.add_menu_path("<Image>/Layer/GPM")              # 新しいレイヤーを足すツールは「レイヤー」
        procedure.set_documentation("上に置いた絵に、下の写真のしわの陰影とゆがみを乗せます",
                                    "既定は見るだけ。オフにすると新しいレイヤーを足し、元の絵は隠します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("strength", "陰影の強さ（%）", None, 0, 100, 70, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("wrinkle", "しわのゆがみ（画素。0 ならゆがめない）", None, 0, decal.MAX_SHIFT, 4,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("smooth", "写真のなめらかさ（ぼかしの半径）", None, 0, decal.MAX_BLUR, 3,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "貼らずに、数だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Decal.__gtype__, sys.argv)
