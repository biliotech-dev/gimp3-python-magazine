#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-23：チラシの価格表示の整形（税込・円・桁区切り）

すること
- 税抜価格か税込価格を入れると、「1,980円（税込）」のような価格の文字を、1 つのテキストレイヤーで画像に足す
- 数字・「円」・かっこの中の大きさの比をそろえる（マークアップで 1 行に。下のそろい（ベースライン）は自動）
- 税込価格は整数で計算する。端数は切り捨て・四捨五入・切り上げから選ぶ
- 表示の型は、国税庁が総額表示の例として示すものから選ぶ

セキュリティと決まり
- 足すのは新しいテキストレイヤー 1 つだけ。ほかのレイヤーは変えない。元に戻す（Ctrl+Z）1 回で消える（T05）
- 使う人の入れた文字は、エスケープしてからマークアップに入れる（「<」などで書式を変えさせない）
- ファイルは書かない。ネットにつながない。外部コマンドを呼ばない。AI は使わない
- 税率と表示のしかたは変わることがある。結果の文に、最新の案内で確かめるよう毎回書く
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, price

PLUG_IN_PROC = "plug-in-gpm-price"
PLUG_IN_BINARY = "gpm-price"
FONT = "Noto Sans CJK JP Bold"


def add_price(image, mk, name, x, y, color):
    font = Gimp.Font.get_by_name(FONT) or Gimp.context_get_font()
    layer = Gimp.TextLayer.new(image, "0", font, 100.0, Gimp.Unit.pixel())
    image.insert_layer(layer, None, 0)
    layer.set_markup(mk)
    layer.set_color(Gegl.Color.new(color))
    layer.set_offsets(x, y)
    layer.set_name(name)
    return layer


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "チラシの価格表示",
                                   ["price", "entered", "rate", "rounding", "style", "label", "size",
                                    "yen-ratio", "note-ratio", "x", "y", "color"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        how, style = g("rounding"), g("style")
        if how not in price.ROUNDINGS or style not in price.STYLES:
            raise ValueError("設定が正しくありません")
        p = price.make_price(g("price"), g("rate"), g("entered"), how)
        label = price.check_label(g("label"))
        _ok, _xres, yres = image.get_resolution()
        mk = price.markup(p, style, label, g("size"), g("yen-ratio"), g("note-ratio"), yres)
        color = g("color")
        if not isinstance(color, str) or not price.re_color(color):
            raise ValueError("色は #RRGGBB の形で入れてください")
        image.undo_group_start()
        try:
            layer = add_price(image, mk, price.plain(p, style, label)[:60], g("x"), g("y"), color)
        finally:
            image.undo_group_end()
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    lines = ["価格表示：" + price.plain(p, style, label) + "（テキストレイヤーを 1 つ足しました）",
             price.describe(p, how)] + price.notes(p, style, how, g("note-ratio")) + [price.DISCLAIMER]
    Gimp.message("\n".join(lines))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, layer))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, p.total))
    return rv


class Price(Gimp.PlugIn):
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
        procedure.set_image_types("*")
        procedure.set_menu_label("チラシの価格表示（税込・円・桁区切り）...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("税込価格を計算して、「1,980円（税込）」のような価格の文字を足します",
                                    "テキストレイヤーを 1 つ足すだけです。ほかのレイヤーは変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("price", "価格（円）", None, 0, price.MAX_PRICE, 1800, GObject.ParamFlags.READWRITE)
        entered = Gimp.Choice.new()
        entered.add("base", 0, "税抜価格を入れた", "")
        entered.add("total", 1, "税込価格を入れた", "")
        procedure.add_choice_argument("entered", "入れた価格", None, entered, "base", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("rate", "税率（%）", None, 0, price.MAX_RATE, 10, GObject.ParamFlags.READWRITE)
        rounding = Gimp.Choice.new()
        for i, k in enumerate(price.ROUNDINGS):
            rounding.add(k, i, price.ROUNDING_NAMES[k], "")
        procedure.add_choice_argument("rounding", "円未満の端数", None, rounding, "floor", GObject.ParamFlags.READWRITE)
        style = Gimp.Choice.new()
        for i, (k, label) in enumerate((("komi", "11,000円（税込）"), ("nuki", "11,000円（税抜価格10,000円）"),
                                        ("uchi", "11,000円（うち消費税額等1,000円）"),
                                        ("nuki-main", "10,000円（税込価格11,000円）"))):
            style.add(k, i, label, "")
        procedure.add_choice_argument("style", "表示の型", None, style, "komi", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("label", "前につける文字（なくてよい）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("size", "数字の大きさ（px）", None, 8.0, 1000.0, 120.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("yen-ratio", "「円」の大きさ（数字に対する比）", None, 0.2, 1.0, 0.5,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("note-ratio", "かっこの中の大きさ（数字に対する比）", None, 0.2, 1.0, 0.35,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("x", "置く位置 x（px）", None, -100000, 100000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("y", "置く位置 y（px）", None, -100000, 100000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "文字の色（#RRGGBB）", None, "#D32F2F", GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足したテキストレイヤー", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("total", "税込価格", None, 0, price.MAX_PRICE, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Price.__gtype__, sys.argv)
