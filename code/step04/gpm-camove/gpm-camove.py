#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-8：選んだところを動かし、残った穴を周りの画素から塗る（AI のモデルは使わない）

すること
- いまの選択範囲の画素を、指定した距離だけずらしたレイヤーを足す
- 残った穴は、周りのいちばん近い画素の色で塗ったレイヤーを足す
- 最初は「見るだけ」。「新しいレイヤーに塗る」で 2 つのレイヤーを足す

セキュリティと決まり
- AI のモデルは動かさない。元の画素は変えない。結果は目安
- 動かすと画像の外にだけ出るときは断る。距離 0 も断る
- ネットにつながない。外部コマンドを呼ばない
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
gi.require_version("Gegl", "0.4")
from gi.repository import Gimp, GLib, GObject, Gegl, Gio

from gpm_core import export, gimp_io, holefill as H, selectai as S
from gpm_core.safety import chosen_base

FMT = "R'G'B'A u8"


def read_layer(layer):
    w, h = layer.get_width(), layer.get_height()
    H.check_size(w, h)
    data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    return w, h, data


def current_mask(image, layer, w, h):
    _ok, ox, oy = layer.get_offsets()
    ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if not nonempty:
        raise H.HoleError("塗るところを、先に選択範囲にしてください")
    mask = bytes(image.get_selection().get_buffer().get(
        Gegl.Rectangle.new(ox, oy, w, h), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))
    if H.hole_count(mask) == 0:
        raise H.HoleError("選択範囲が、選んだレイヤーと重なっていません")
    return mask


def add_layer(image, layer, name, rgba, w, h):
    _ok, ox, oy = layer.get_offsets()
    new = Gimp.Layer.new(image, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    image.insert_layer(new, layer.get_parent(), image.get_item_position(layer))
    new.set_offsets(ox, oy)
    buf = new.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, rgba)
    buf.flush()
    new.update(0, 0, w, h)
    return new


def write_png(folder, name, data, w, h):
    if folder is None:
        raise H.HoleError("保存先のフォルダを選んでください")
    dst = chosen_base(folder)
    target = export.reserve_output(dst, name)
    try:
        target.write_bytes(H.rgba_png(data, w, h))
    except Exception:
        export.release_output(target)
        raise
    return target


def one_layer(drawables):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group() \
            or isinstance(drawables[0], Gimp.TextLayer):
        raise H.HoleError("ふつうのレイヤーを 1 つだけ選んでください")
    return drawables[0]


def finish(procedure, run_mode, written, lines):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    Gimp.displays_flush()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def fail(procedure, e):
    return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))

PROC = "plug-in-gpm-camove"
PLUG_IN_BINARY = "gpm-camove"
FIELDS = ['offset-x', 'offset-y', 'output-folder', 'mode']
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーに塗る", "write": "塗った画素を書き出す"}

def make(image, layer, g):
    H.refuse_real_model(None)
    mode = g("mode")
    if mode not in MODES:
        raise H.HoleError("することの選び方がちがいます")
    dx, dy = int(g("offset-x")), int(g("offset-y"))
    w, h, data = read_layer(layer)
    mask = current_mask(image, layer, w, h)
    moved = H.moved_pixels(data, mask, w, h, dx, dy)
    filled = H.nearest_fill(data, mask, w, h)
    n_move = sum(1 for i in range(0, len(moved), 4) if moved[i + 3])
    lines = [f"動かした画素 {n_move}（ずらす距離 {dx},{dy}）"] + H.describe_fill("残った穴を塗る", filled, w, h)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        a = add_layer(image, layer, "塗った穴", filled, w, h)
        b = add_layer(image, layer, "動かしたところ", moved, w, h)
        lines.append(f"「{a.get_name()}」と「{b.get_name()}」を足しました。元のレイヤーは変えていません")
        return written, lines
    folder = gimp_io.gfile_to_path(g("output-folder"))
    for name, buf in (("moved.png", moved), ("moved-hole.png", filled)):
        target = write_png(folder, name, buf, w, h)
        written.append(target)
        lines.append(f"→ {target.name}")
    return written, lines


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "選んだところを動かして周りから塗る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables)
        image.undo_group_start()
        try:
            written, lines = make(image, layer, g)
        finally:
            image.undo_group_end()
    except Exception as e:
        return fail(procedure, e)
    return finish(procedure, run_mode, written, lines)


class Plug(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("選んだところを動かして周りから塗る...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("選んだ画素を動かし、残った穴を周りの画素から塗ります",
                                    "AI のモデルは使いません。結果は目安です。元の画素は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("offset-x", "横に動かす距離（画素）", None, -100000, 100000, 40, rw)
        procedure.add_int_argument("offset-y", "縦に動かす距離（画素）", None, -100000, 100000, 0, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)

        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Plug.__gtype__, sys.argv)
