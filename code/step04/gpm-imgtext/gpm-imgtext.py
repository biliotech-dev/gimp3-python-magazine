#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-19：画像の文字らしい塊の位置だけを探す（OCR のモデルは使わない・文字は読まない）

すること
- 暗い塊の外接四角を出す。中の文字は読まない
- 見るだけ／四角の位置に「（未入力）」の文字レイヤーを足す／四角を描いた PNG を書き出す
- OCR のモデルも Tesseract も使わない。元の画素は変えない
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


from gpm_core import imgtext as T

PROC = "plug-in-gpm-imgtext"
PLUG_IN_BINARY = "gpm-imgtext"
ERR = T.ImgTextError
DIALOG = "文字らしい塊の位置を探す"
MENU = "文字らしい塊の位置を探す..."
FIELDS = ["mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "未入力の文字レイヤーを足す", "write": "四角を書き出す"}
PLACEHOLDER = "（未入力）"


def draw_boxes(data, w, h, boxes):
    px = bytearray(data)
    for x, y, bw, bh in boxes:
        for i in range(bw):
            for yy in (y, y + bh - 1):
                if 0 <= yy < h and 0 <= x + i < w:
                    j = (yy * w + x + i) * 4
                    px[j:j + 4] = bytes((220, 40, 40, 255))
        for i in range(bh):
            for xx in (x, x + bw - 1):
                if 0 <= y + i < h and 0 <= xx < w:
                    j = ((y + i) * w + xx) * 4
                    px[j:j + 4] = bytes((220, 40, 40, 255))
    return bytes(px)


def work(image, drawables, g):
    T.refuse_real_model(None)
    layer = one_layer(drawables, ERR)
    w, h, data = read_layer(layer, T.check_size)
    boxes = T.find_boxes(data, w, h)
    lines = [T.describe(boxes), T.NOTE]
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        font = Gimp.Font.get_by_name("Noto Sans CJK JP")
        if font is None:
            font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
        _ok, ox, oy = layer.get_offsets()
        for i, (x, y, bw, bh) in enumerate(boxes, 1):
            t = Gimp.TextLayer.new(image, PLACEHOLDER, font, max(10.0, min(bw, bh, 24)), Gimp.Unit.pixel())
            image.insert_layer(t, layer.get_parent(), image.get_item_position(layer))
            t.set_color(Gegl.Color.new("#222222"))
            t.set_offsets(ox + x, oy + y)
        lines.append("「" + PLACEHOLDER + "」の文字レイヤーを " + str(len(boxes)) + " 枚足しました。元の画素は変えていません。文字は読んでいません")
        return [], lines
    if mode == "write":
        marked = draw_boxes(data, w, h, boxes)
        target = write_png(g("output-folder"), "boxes.png", marked, w, h, ERR)
        lines.append("→ " + target.name)
        return [target], lines
    raise ERR("することの選び方がちがいます")


class Plugin(Gimp.PlugIn):
    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label(MENU)
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        rw = GObject.ParamFlags.READWRITE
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
