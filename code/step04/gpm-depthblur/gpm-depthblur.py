#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-14：深さに応じてぼかす（深さのモデルは使わない・レンズそのものではない）

すること
- 深さは、下のレイヤー（灰色）か、直線の坂だけを使う。深さの推定モデルは使わない
- 見るだけ／新しいレイヤーにぼかす／書き出す

セキュリティと決まり
- GPM_AI_ALLOW_REAL_CALLS を立てても開かない
- 深さのモデルも、有料の API も使わない。キーを置く場所もない
- 元の画素は変えない。ネットにつながない。外部コマンドを呼ばない
- 「カメラのレンズそのもの」とは言わない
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

from gpm_core import depthuse as D

PROC = "plug-in-gpm-depthblur"
PLUG_IN_BINARY = "gpm-depthblur"
ERR = D.DepthUseError
DIALOG = "深さに応じてぼかす"
MENU = "深さに応じてぼかす..."
FIELDS = ["depth-mode", "min-r", "max-r", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーにぼかす", "write": "書き出す"}
DEPTHS = {"slope-x": "左が近く、右が遠い坂", "slope-y": "上が近く、下が遠い坂", "below": "下のレイヤーを深さにする"}


def depth_of(image, layer, w, h, mode):
    if mode == "slope-x":
        return D.linear_height(w, h, 0, 0, w - 1, 0)
    if mode == "slope-y":
        return D.linear_height(w, h, 0, 0, 0, h - 1)
    if mode == "below":
        below = layer_below(image, layer, D.DepthUseError, "深さのレイヤー")
        if below.get_width() != w or below.get_height() != h:
            raise D.DepthUseError("深さのレイヤーは、選んだレイヤーと同じ大きさにしてください")
        _w, _h, raw = read_layer(below, D.check_size)
        return D.height_from_gray(raw, w, h)
    raise D.DepthUseError("深さの選び方がちがいます")


def make(image, layer, g):
    D.refuse_real_model(None)
    mode = g("mode")
    if mode not in MODES:
        raise D.DepthUseError("することの選び方がちがいます")
    w, h, data = read_layer(layer, D.check_size)
    depth = depth_of(image, layer, w, h, g("depth-mode"))
    min_r, max_r = int(g("min-r")), int(g("max-r"))
    out = D.blur_by_depth(data, w, h, depth, min_r, max_r)
    lines = D.describe_blur(min_r, max_r)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        new = add_layer(image, layer, "ぼかしたところ", out, w, h)
        lines.append(f"「{new.get_name()}」を足しました。元のレイヤーは変えていません")
        return written, lines
    target = write_png(gimp_io.gfile_to_path(g("output-folder")), "blurred.png", out, w, h, D.DepthUseError)
    written.append(target)
    lines.append(f"→ {target.name}")
    return written, lines


def add_args(procedure, rw):
    choice = Gimp.Choice.new()
    for i, (k, label) in enumerate(DEPTHS.items()):
        choice.add(k, i, label, "")
    procedure.add_choice_argument("depth-mode", "深さの決め方", None, choice, "slope-x", rw)
    procedure.add_int_argument("min-r", "近い側のぼかし（画素）", None, 0, 12, 0, rw)
    procedure.add_int_argument("max-r", "遠い側のぼかし（画素）", None, 0, 12, 6, rw)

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

