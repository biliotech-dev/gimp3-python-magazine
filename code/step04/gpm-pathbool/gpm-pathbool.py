#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-20：パスを重ねて合体・型抜きする（外の演算ライブラリは使わない）

すること
- 選んだ 2 つのパスを、画素のマスクで合体・型抜き・重なりし、新しいパスと塗ったレイヤーを足す
- 見るだけ／新しいパスに出す／塗った PNG を書き出す
- shapely や pyclipper は使わない。元の画素は変えない。完全なベクター演算ではない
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


from gpm_core import pathbool as P

PROC = "plug-in-gpm-pathbool"
PLUG_IN_BINARY = "gpm-pathbool"
ERR = P.PathBoolError
DIALOG = "パスを重ねて合体・型抜きする"
MENU = "パスを重ねて合体・型抜きする..."
FIELDS = ["op", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいパスに出す", "write": "塗った画素を書き出す"}
OPS = {"union": "合体", "subtract": "型抜き", "intersect": "重なり"}


def path_poly(path):
    strokes = list(path.get_strokes())
    if not strokes:
        raise ERR("パスに線がありません")
    _kind, flat, _closed = path.stroke_get_points(strokes[0])
    if len(flat) < 6 or len(flat) % 6:
        raise ERR("パスの点の数が合いません")
    pts = [(flat[i + 2], flat[i + 3]) for i in range(0, len(flat), 6)]
    return P.check_poly(pts, path.get_name() or "パス")


def two_paths(image):
    paths = list(image.get_selected_paths() or [])
    if len(paths) != 2:
        raise ERR("演算するパスを 2 つ選んでください")
    return paths[0], paths[1]


def mask_rgba(mask, w, h):
    out = bytearray(w * h * 4)
    for i, v in enumerate(mask):
        if v:
            out[i * 4:i * 4 + 4] = bytes((40, 40, 40, 255))
    return bytes(out)


def add_path(image, name, poly):
    p = Gimp.Path.new(image, name)
    flat = []
    for x, y in poly:
        flat += [x, y, x, y, x, y]
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, True)
    image.insert_path(p, None, 0)
    return p


def add_mask_layer(image, drawables, name, rgba, w, h):
    base = drawables[0] if drawables and isinstance(drawables[0], Gimp.Layer) else None
    if base is not None and not base.is_group():
        add_layer(image, base, name, rgba, w, h, 0, 0)
        return
    new = Gimp.Layer.new(image, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    image.insert_layer(new, None, 0)
    new.set_offsets(0, 0)
    buf = new.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, rgba)
    buf.flush()
    new.update(0, 0, w, h)


def work(image, drawables, g):
    a_path, b_path = two_paths(image)
    w, h = image.get_width(), image.get_height()
    P.check_size(w, h)
    op = g("op")
    poly, mask = P.operate(path_poly(a_path), path_poly(b_path), op, w, h)
    lines = [P.describe(op, len(poly)), P.NOTE]
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        add_path(image, "演算したパス", poly)
        add_mask_layer(image, list(drawables or []), "演算したところ", mask_rgba(mask, w, h), w, h)
        lines.append("「演算したパス」と「演算したところ」を足しました。元の画素は変えていません")
        return [], lines
    if mode == "write":
        target = write_png(g("output-folder"), "bool.png", mask_rgba(mask, w, h), w, h, ERR)
        lines.append("→ " + target.name)
        return [target], lines
    raise ERR("することの選び方がちがいます")


class Plugin(Gimp.PlugIn):
    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label(MENU)
        procedure.add_menu_path("<Image>/Paths/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        rw = GObject.ParamFlags.READWRITE
        op = Gimp.Choice.new()
        for i, (k, label) in enumerate(OPS.items()):
            op.add(k, i, label, "")
        procedure.add_choice_argument("op", "演算", None, op, "union", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        return procedure


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, DIALOG, FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        written, lines = work(image, list(drawables), config.get_property)
        return finish(procedure, run_mode, written, lines)
    except Exception as e:
        return fail(procedure, e)


Gimp.main(Plugin.__gtype__, sys.argv)
