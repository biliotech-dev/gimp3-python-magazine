#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-19：カラールックアップ（Photoshop の「カラールックアップ」の代わりに、3D LUT の .cube をかける）

すること
- 選んだ .cube を全部確かめてから読み、選んだレイヤーの色を置きかえる
- 結果は、選んだレイヤーのすぐ上に新しいレイヤーとして足す。元のレイヤーは変えない（効き具合は不透明度で）
- 透明なところは、透明なまま

決まり
- AI ではない。外部ライブラリ（numpy など）・ネット・外部コマンド・一時ファイルは使わない
- .cube はプログラムとして動かさない。数として読むだけ。ファイルには何も書かない
"""
import sys
from array import array

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import cubelut, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-cubelut"
PLUG_IN_BINARY = "gpm-cubelut"
FIELDS = ["lut-file", "opacity"]


def is_plain(item):
    return isinstance(item, Gimp.Layer) and not item.is_group() and not isinstance(item, Gimp.TextLayer)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "カラールックアップ（.cube）", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if image.get_base_type() != Gimp.ImageBaseType.RGB:
            raise ValueError("RGB の画像で使ってください")
        if len(drawables) != 1 or not is_plain(drawables[0]):
            raise ValueError("LUT をかけたい、ふつうのレイヤーを 1 つだけ選んでください")
        path = gimp_io.gfile_to_path(g("lut-file"))
        if path is None:
            raise ValueError(".cube のファイルを選んでください")
        src = drawables[0]
        w, h = src.get_width(), src.get_height()
        cubelut.check_pixels(w, h)
        cube = cubelut.read_file(path)                       # 画素を読む前に、ファイルを全部確かめる
        rect = Gegl.Rectangle.new(0, 0, w, h)
        px = array("I")
        px.frombytes(bytes(src.get_buffer().get(rect, 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)))
        if sys.byteorder != "little":
            px.byteswap()
        out_px, n_colors = cubelut.apply(px, cube)
        if sys.byteorder != "little":
            out_px.byteswap()
        name = safety.clean_text(cube.title or path.stem, "?")[:60]
        image.undo_group_start()
        try:
            out = Gimp.Layer.new(image, f"LUT（{name}）", w, h, Gimp.ImageType.RGBA_IMAGE, float(g("opacity")),
                                 Gimp.LayerMode.NORMAL)
            image.insert_layer(out, src.get_parent(), image.get_item_position(src))   # 選んだレイヤーのすぐ上
            _ok, ox, oy = src.get_offsets()
            out.set_offsets(ox, oy)
            buf = out.get_buffer()
            buf.set(rect, "R'G'B'A u8", out_px.tobytes())
            buf.flush()
            out.update(0, 0, w, h)
        finally:
            image.undo_group_end()
        lines = [f"「{safety.clean_text(src.get_name(), '?')}」の上に、{cubelut.describe(cube)} をかけたレイヤーを足しました（不透明度 {g('opacity')}）",
                 f"計算した色：{n_colors:,} 色。元のレイヤーは変えていません"]
        if cube.clipped:
            lines.append(cubelut.clip_note(cube))                # 注意は、別の行に
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class CubeLut(Gimp.PlugIn):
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
        procedure.set_menu_label("カラールックアップ（.cube）...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("3D LUT（.cube）をかけたレイヤーを、上に足します",
                                    "元のレイヤーは変えません。.cube は数として読むだけです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("lut-file", "LUT のファイル（.cube）", None,
                                    Gimp.FileChooserAction.OPEN, False, None, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("opacity", "効き具合（不透明度）", None, 0, 100, 100, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(CubeLut.__gtype__, sys.argv)
