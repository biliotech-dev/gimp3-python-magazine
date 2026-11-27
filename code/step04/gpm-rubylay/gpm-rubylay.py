#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-42：親文字にルビ（ふりがな）を並べる（読みは自動では引かない）。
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


from gpm_core import rubylay as R

PROC = "plug-in-gpm-rubylay"
PLUG_IN_BINARY = "gpm-rubylay"
ERR = R.RubyError
DIALOG = "親文字にルビを並べる"
MENU = "親文字にルビを並べる..."
FIELDS = ["pairs-text", "base-size", "start-x", "start-y", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーに並べる", "write": "書き出す"}


def _font():
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold") or Gimp.context_get_font()
    if font is None:
        raise ERR("文字を置くフォントが見つかりませんでした")
    return font


def _measure_pairs(pairs, base_size, font):
    rsize = max(8, base_size // 2)
    probe = Gimp.Image.new(1000, 300, Gimp.ImageBaseType.RGB)
    widths = []
    try:
        for p in pairs:
            bt = Gimp.TextLayer.new(probe, p.base, font, float(base_size), Gimp.Unit.pixel())
            probe.insert_layer(bt, None, 0)
            bw = bt.get_width()
            rw = 0
            if p.ruby:
                rt = Gimp.TextLayer.new(probe, p.ruby, font, float(rsize), Gimp.Unit.pixel())
                probe.insert_layer(rt, None, 0)
                rw = rt.get_width()
            widths.append((bw, rw))
    finally:
        probe.delete()
    return widths


def _add_placed(image, placed, font):
    group = Gimp.GroupLayer.new(image, "ルビ付き")
    image.insert_layer(group, None, 0)
    bcol = Gegl.Color.new("#222222")
    rcol = Gegl.Color.new("#444444")
    for idx, c in enumerate(placed):
        tl = Gimp.TextLayer.new(image, c.text, font, float(c.size), Gimp.Unit.pixel())
        image.insert_layer(tl, group, idx)
        tl.set_color(bcol if c.kind == "base" else rcol)
        tl.set_offsets(c.x, c.y)
    return group


def work(image, drawables, g):
    if image is None:
        raise ERR("画像を開いてから実行してください")
    pairs = R.parse_pairs(g("pairs-text"))
    base_size = int(g("base-size"))
    sx = int(g("start-x"))
    sy = int(g("start-y"))
    font = _font()
    widths = _measure_pairs(pairs, base_size, font)
    placed = R.layout_measured(pairs, widths, sx, sy, base_size)
    lines = [R.describe(pairs), R.NOTE]
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        _add_placed(image, placed, font)
        lines.append("「ルビ付き」を足しました。元のレイヤーは変えていません。読みは自動では引いていません")
        return [], lines
    if mode == "write":
        tmp = image.duplicate()
        try:
            _add_placed(tmp, placed, font)
            vis = Gimp.Layer.new_from_visible(tmp, tmp, "書き出し")
            tmp.insert_layer(vis, None, 0)
            w, h = vis.get_width(), vis.get_height()
            data = bytes(vis.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        finally:
            tmp.delete()
        target = write_png(g("output-folder"), "rubylay.png", data, w, h, ERR)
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
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_string_argument("pairs-text", "親文字とよみ（例：写真|しゃしん）", None, "写真|しゃしん、手元|てもと", rw)
        procedure.add_int_argument("base-size", "親文字の大きさ", None, 12, 120, 24, rw)
        procedure.add_int_argument("start-x", "置く左の位置", None, 0, 2000, 16, rw)
        procedure.add_int_argument("start-y", "置く上の位置", None, 0, 2000, 36, rw)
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
