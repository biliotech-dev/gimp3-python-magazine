#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-5：ピントの合ったところを選ぶ（焦点領域を選択）

すること
- 選んだレイヤーで、ピントの合ったところ（細かい模様がくっきりしているところ）を見つけ、選択範囲にする
- 選択範囲のコピーを、チャンネル「ピントの合ったところ」にも残す（あとから選び直せる）

決まり
- AI ではない手元の計算（ラプラシアン）。外部ライブラリ・ネット・外部コマンドは使わない（DESIGN.md 7.1 の AI の決まりの外）
- 長い辺 640px に縮めて調べ、マスクを画像の大きさに戻す。一時ファイルは作らない
- レイヤーの画素は変えない。見つからなければ、選択範囲も変えない（T05）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import focus, gimp_io

PLUG_IN_PROC = "plug-in-gpm-focus"
PLUG_IN_BINARY = "gpm-focus"
FIELDS = ["shift", "feather", "save-channel"]
FMT = "R'G'B'A u8"
CHANNEL_NAME = "ピントの合ったところ"


def read_small(image, layer):
    """レイヤーを画像の大きさのまま 1 枚にし、調べる大きさに縮めて、画素を読む。"""
    one = gimp_io.layer_to_image(image, layer, fit="canvas")
    if one is None:
        raise ValueError("レイヤーが画像の外にあります")
    try:
        w, h = focus.analysis_size(one.get_width(), one.get_height())
        gimp_io.scale_to(one, w, h)
        src = one.get_layers()[0]
        src.resize_to_image_size()          # 1 枚にしても、レイヤーはもとの大きさと位置のまま（画像いっぱいにする）
        data = bytes(src.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        one.delete()
    return w, h, data


def mask_to_selection(image, mask, w, h):
    """マスクを α に入れたレイヤーを作り、画像の大きさに戻して、選択範囲にする。"""
    pic = Gimp.Layer.new(image, "mask", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    image.insert_layer(pic, None, 0)
    try:
        buf = pic.get_buffer()
        buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, bytes(v for m in mask for v in (255, 255, 255, m)))
        buf.flush()
        pic.scale(image.get_width(), image.get_height(), False)
        pic.set_offsets(0, 0)
        image.select_item(Gimp.ChannelOps.REPLACE, pic)
    finally:
        image.remove_layer(pic)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ピントの合ったところを選ぶ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer):
            raise ValueError("レイヤーを 1 つだけ選んでください")
        w, h, px = read_small(image, drawables[0])
        mask, info = focus.focus_mask(px, w, h, g("shift"))
        if info["selected"] == 0:
            raise ValueError("ピントの合ったところが見つかりませんでした。選択範囲は変えていません")
        image.undo_group_start()
        try:
            mask_to_selection(image, mask, w, h)
            if g("feather") > 0:
                Gimp.Selection.feather(image, g("feather"))
            if g("save-channel"):
                ch = Gimp.Selection.save(image)
                ch.set_name(CHANNEL_NAME)
        finally:
            image.undo_group_end()
        lines = [f"ピントの合ったところを選びました（画像の {info['selected'] * 100:.1f}%）",
                 f"調べた大きさ {w}×{h}、しきい値 {info['threshold']:.1f}（写真ごとに決めた値）"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Focus(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("RGB*, GRAY*")
        procedure.set_menu_label("ピントの合ったところを選ぶ...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("選んだレイヤーで、ピントの合ったところを選択範囲にします",
                                    "AI ではない計算（ラプラシアン）です。レイヤーの画素は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("shift", "しきい値の調整（%。＋で狭く、−で広く）", None, -50, 50, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("feather", "境目をぼかす（px）", None, 0, 100, 4, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("save-channel", "チャンネルにも残す", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Focus.__gtype__, sys.argv)
