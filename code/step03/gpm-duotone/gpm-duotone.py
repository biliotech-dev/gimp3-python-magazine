#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-18：ダブルトーン（Photoshop のダブルトーンの、見た目だけの再現）

すること
- 選んだレイヤーの明るさから、墨ともう 1 色のインキで刷ったような色を作る
- 結果は、選んだレイヤーのすぐ上に新しいレイヤーとして足す。元のレイヤーは変えない
- 紙の白は白のまま。透明なところは、透明なまま

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンド・一時ファイルは使わない
- 画像のモードは変えない（グレースケールにしない）
- 印刷用のダブルトーンのデータ（2 版の分版）は作らない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import duotone, gimp_io

PLUG_IN_PROC = "plug-in-gpm-duotone"
PLUG_IN_BINARY = "gpm-duotone"
FIELDS = ["inks", "custom-ink", "strength"]


def is_plain(item):
    return isinstance(item, Gimp.Layer) and not item.is_group() and not isinstance(item, Gimp.TextLayer)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ダブルトーン", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if image.get_base_type() != Gimp.ImageBaseType.RGB:
            raise ValueError("RGB の画像で使ってください（グレースケールやインデックスでは、色が出せません）")
        if len(drawables) != 1 or not is_plain(drawables[0]):
            raise ValueError("ダブルトーンにしたい、ふつうのレイヤーを 1 つだけ選んでください")
        src = drawables[0]
        w, h = src.get_width(), src.get_height()
        duotone.check_pixels(w, h)
        label, ink = duotone.pick(g("inks"), g("custom-ink"))   # 読む前に、全部を確かめる
        tabs = duotone.tables(ink, g("strength"))
        rect = Gegl.Rectangle.new(0, 0, w, h)
        gray = src.get_buffer().get(rect, 1.0, "Y'A u8", Gegl.AbyssPolicy.NONE)
        rgba = duotone.apply(bytes(gray), tabs)
        image.undo_group_start()
        try:
            out = Gimp.Layer.new(image, f"ダブルトーン（{label}）", w, h, Gimp.ImageType.RGBA_IMAGE, 100.0,
                                 Gimp.LayerMode.NORMAL)
            parent = src.get_parent()
            image.insert_layer(out, parent, image.get_item_position(src))   # 選んだレイヤーのすぐ上
            _ok, ox, oy = src.get_offsets()
            out.set_offsets(ox, oy)
            buf = out.get_buffer()
            buf.set(rect, "R'G'B'A u8", rgba)
            buf.flush()
            out.update(0, 0, w, h)
        finally:
            image.undo_group_end()
        lines = [f"「{src.get_name()}」の上に、ダブルトーン（{label}・インキ 2 の濃さ {g('strength')}）のレイヤーを足しました",
                 "元のレイヤーは変えていません。見た目の再現なので、印刷用の 2 版のデータではありません"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Duotone(Gimp.PlugIn):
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
        procedure.set_menu_label("ダブルトーン...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("墨ともう 1 色で刷ったような見た目のレイヤーを、上に足します",
                                    "元のレイヤーは変えません。印刷用のダブルトーンのデータは作りません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        inks = Gimp.Choice.new()
        for i, (k, (label, _c)) in enumerate(duotone.PRESETS.items()):
            inks.add(k, i, label, "")
        inks.add("custom", len(duotone.PRESETS), "墨＋好きな色", "")
        procedure.add_choice_argument("inks", "インキの組み合わせ", None, inks, "blue", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("custom-ink", "好きな色（#2a7f3c のように）", None, "#2a7f3c", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("strength", "インキ 2 の濃さ", None, 0, 100, 100, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Duotone.__gtype__, sys.argv)
