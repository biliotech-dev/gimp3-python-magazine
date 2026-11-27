#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-11：指定した位置のまわりをゆがめる（顔を探すモデルは使わない）

すること
- 中心・移動量・半径は、使う人が数値で指定する。顔の特徴点は取らない
- 見るだけ／新しいレイヤーにゆがめる／書き出す

セキュリティと決まり
- GPM_AI_ALLOW_REAL_CALLS を立てても開かない
- 顔を探すモデルも、有料の API も使わない。キーを置く場所もない
- 元の画素は変えない。ネットにつながない。外部コマンドを呼ばない
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
gi.require_version("Gegl", "0.4")
from gi.repository import Gimp, GLib, GObject, Gegl, Gio

from gpm_core import export, gimp_io, pngio
from gpm_core.safety import chosen_base

FMT = "R'G'B'A u8"


def rgba_png(data, w, h):
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    return pngio.write(w, h, 4, rows)


def read_layer(layer, check):
    w, h = layer.get_width(), layer.get_height()
    check(w, h)
    data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    return w, h, data


def selection_mask(image, layer, w, h, err, required=False):
    _ok, ox, oy = layer.get_offsets()
    ok, nonempty, *_rest = Gimp.Selection.bounds(image)
    if not nonempty:
        if required:
            raise err("合わせるところを、先に選択範囲にしてください")
        return None
    mask = bytes(image.get_selection().get_buffer().get(
        Gegl.Rectangle.new(ox, oy, w, h), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))
    if required and sum(1 for v in mask if v >= 128) == 0:
        raise err("選択範囲が、選んだレイヤーと重なっていません")
    return mask


def add_layer(image, layer, name, rgba, w, h, ox=None, oy=None):
    if ox is None:
        _ok, ox, oy = layer.get_offsets()
    new = Gimp.Layer.new(image, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    image.insert_layer(new, layer.get_parent(), image.get_item_position(layer))
    new.set_offsets(ox, oy)
    buf = new.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, rgba)
    buf.flush()
    new.update(0, 0, w, h)
    return new


def write_png(folder, name, data, w, h, err):
    if folder is None:
        raise err("保存先のフォルダを選んでください")
    dst = chosen_base(folder)
    target = export.reserve_output(dst, name)
    try:
        target.write_bytes(rgba_png(data, w, h))
    except Exception:
        export.release_output(target)
        raise
    return target


def one_layer(drawables, err):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group() \
            or isinstance(drawables[0], Gimp.TextLayer):
        raise err("ふつうのレイヤーを 1 つだけ選んでください")
    return drawables[0]


def layer_below(image, layer, err, label="下のレイヤー"):
    layers = list(image.get_layers())
    pos = image.get_item_position(layer)
    if pos + 1 >= len(layers):
        raise err(f"{label}を、選んだレイヤーの下に置いてください")
    below = layers[pos + 1]
    if below.is_group() or isinstance(below, Gimp.TextLayer):
        raise err(f"{label}は、ふつうのレイヤーにしてください")
    return below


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

from gpm_core import localwarp as W

PROC = "plug-in-gpm-localwarp"
PLUG_IN_BINARY = "gpm-localwarp"
ERR = W.WarpPtsError
DIALOG = "選んだ点を動かしてゆがめる"
MENU = "選んだ点を動かしてゆがめる..."
FIELDS = ["center-x", "center-y", "offset-x", "offset-y", "radius", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーにゆがめる", "write": "書き出す"}


def make(image, layer, g):
    W.refuse_real_model(None)
    mode = g("mode")
    if mode not in MODES:
        raise W.WarpPtsError("することの選び方がちがいます")
    w, h, data = read_layer(layer, W.check_size)
    mask = selection_mask(image, layer, w, h, W.WarpPtsError, required=False)
    cx, cy = float(g("center-x")), float(g("center-y"))
    dx, dy = float(g("offset-x")), float(g("offset-y"))
    radius = float(g("radius"))
    out = W.local_move(data, w, h, cx, cy, dx, dy, radius, mask)
    lines = W.describe(cx, cy, dx, dy, radius)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        new = add_layer(image, layer, "ゆがめたところ", out, w, h)
        lines.append(f"「{new.get_name()}」を足しました。元のレイヤーは変えていません")
        return written, lines
    target = write_png(gimp_io.gfile_to_path(g("output-folder")), "warped.png", out, w, h, W.WarpPtsError)
    written.append(target)
    lines.append(f"→ {target.name}")
    return written, lines


def add_args(procedure, rw):
    procedure.add_double_argument("center-x", "中心の横（画素）", None, 0, 100000, 20, rw)
    procedure.add_double_argument("center-y", "中心の縦（画素）", None, 0, 100000, 20, rw)
    procedure.add_double_argument("offset-x", "横に動かす距離（画素）", None, -80, 80, 8, rw)
    procedure.add_double_argument("offset-y", "縦に動かす距離（画素）", None, -80, 80, 0, rw)
    procedure.add_double_argument("radius", "半径（画素）", None, 1, 200, 16, rw)

def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, DIALOG, FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables, ERR)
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
        rw = GObject.ParamFlags.READWRITE
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label(MENU)
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        add_args(procedure, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        if "output-folder" in FIELDS:
            procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        return procedure


Gimp.main(Plug.__gtype__, sys.argv)

