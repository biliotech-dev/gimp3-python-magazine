#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-43：スクリーントーン（網点）にする（CLIP STUDIO PAINT のトーンの「線数」「角度」の代わり）

すること
- 選んだレイヤーの複製を、すぐ上に足し、画像と同じ大きさ・位置（左上が 0,0）にそろえてから、GIMP の「新聞印刷」（GEGL の newsprint）を、あとから直せるフィルターとしてつける
- 線数（1 インチあたりの網点の列の数）は、画像の解像度で px の周期に直す。網点の形と角度も決めて渡す
- 同じ設定で、灰色 10〜90% の見本を見えない画像で網点にし、黒の割合を数えて出す（灰色の濃さと黒の割合は同じにならない）

決まり
- AI ではない。ネット・外部コマンドは使わない。もとのレイヤーは変えない。ファイルは書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, safety, screentone

PROC = "plug-in-gpm-screentone"
PLUG_IN_BINARY = "gpm-screentone"
FIELDS = ["lpi", "angle", "shape"]


def tone(layer, name, s):
    """layer に newsprint を、あとから直せるフィルターとしてつける。"""
    f = Gimp.DrawableFilter.new(layer, "gegl:newsprint", name)
    c = f.get_config()
    for k, v in s.items():
        c.set_property(k, v)
    f.update()
    layer.append_filter(f)
    return f


def coverage(s):
    """灰色の見本を、同じ設定で網点にして、黒の割合を数える（見えない画像。すぐ消す）。"""
    side = int(min(800, max(64, round(s["period"] * 8))))
    n = len(screentone.PATCHES)
    tmp = Gimp.Image.new(side * n, side, Gimp.ImageBaseType.RGB)
    try:
        for i, g in enumerate(screentone.PATCHES):
            gimp_io.add_rect_layer(tmp, None, f"灰色 {g}%", i * side, 0, side, side, screentone.gray_hex(g))
        l = tmp.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        tone(l, "見本", s)
        tmp.flatten()
        l = tmp.get_layers()[0]
        out = []
        for i, g in enumerate(screentone.PATCHES):
            lum = bytes(l.get_buffer().get(Gegl.Rectangle.new(i * side, 0, side, side), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))
            out.append((g, screentone.black_ratio(lum)))
        return out
    finally:
        tmp.delete()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "スクリーントーンにする", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    image.undo_group_start()
    copy = None
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer):
            raise ValueError("レイヤーを 1 枚だけ選んでください")
        src = drawables[0]
        if src.is_group():
            raise ValueError("グループには使えません。中のレイヤーを選ぶか、まとめてから使ってください")
        if src.is_text_layer():
            raise ValueError("文字レイヤーには使えません。複製をラスタライズしてから使ってください")
        safety.check_image_size(src.get_width(), src.get_height())
        lpi, angle, shape = g("lpi"), g("angle"), g("shape")
        _ok, xres, yres = image.get_resolution()
        yres = screentone.check_square(xres, yres)
        s = screentone.settings(yres, lpi, angle, shape)
        name = screentone.layer_name(lpi, angle, shape)
        copy = Gimp.Layer.new_from_drawable(src, image)
        parent = src.get_parent()
        image.insert_layer(copy, parent, image.get_item_position(src))      # もとのすぐ上
        copy.set_name(name)
        _ok, ox, oy = copy.get_offsets()
        cw, ch, W, H = copy.get_width(), copy.get_height(), image.get_width(), image.get_height()
        moved = (ox, oy, cw, ch) != (0, 0, W, H)
        cut = ox < 0 or oy < 0 or ox + cw > W or oy + ch > H
        copy.resize_to_image_size()       # 網点の並びはレイヤーの左上が基準。画像の左上にそろえて、位置のちがうレイヤーどうしもつなげる
        tone(copy, name, s)
        lines = [f"「{name}」を足しました（もとの「{safety.clean_text(src.get_name())[:40]}」のすぐ上。もとのレイヤーは変えていません）",
                 f"{yres:g}dpi で {lpi} 線なので、網点は {s['period']:g}px ごと。角度 {s['angle']:g} 度・形 {screentone.SHAPES[shape]}"
                 "（フィルターとしてつけたので、あとから直せます）",
                 "濃さの見本（同じ設定で数えた黒の割合）：" + screentone.table(coverage(s))]
        if moved:
            lines.append(f"網点の並びを画像の左上にそろえるため、複製は画像と同じ大きさにしました（もとの左上は {ox},{oy}"
                         + ("。画像の外にはみ出した部分は、複製では切りました）" if cut else "）"))
        lines += screentone.notes(yres, lpi)
    except Exception as e:
        if copy is not None and copy.is_valid():
            image.remove_layer(copy)          # とちゅうで失敗したら、足した複製を残さない
        image.undo_group_end()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    image.undo_group_end()
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class ScreenTone(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("*")
        procedure.set_menu_label("スクリーントーンにする（網点）...")
        procedure.add_menu_path("<Image>/Layer/GPM")        # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("選んだレイヤーの複製を、線数と角度を決めた網点にします",
                                    "もとのレイヤーは変えません。ファイルは書きません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        lo, hi, default = screentone.LPI
        procedure.add_int_argument("lpi", "線数（1 インチあたり）", None, lo, hi, default, GObject.ParamFlags.READWRITE)
        lo, hi, default = screentone.ANGLE
        procedure.add_double_argument("angle", "角度（度）", None, lo, hi, default, GObject.ParamFlags.READWRITE)
        sh = Gimp.Choice.new()
        for i, (k, v) in enumerate(screentone.SHAPES.items()):
            sh.add(k, i, v, "")
        procedure.add_choice_argument("shape", "網点の形", None, sh, "circle", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ScreenTone.__gtype__, sys.argv)
