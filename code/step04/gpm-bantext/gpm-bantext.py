#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-44：指定した枠に用意した訳文を乗せる（OCR と自動翻訳は動かさない）。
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


from gpm_core import bantext as B

PROC = "plug-in-gpm-bantext"
PLUG_IN_BINARY = "gpm-bantext"
ERR = B.BanTextError
DIALOG = "指定した枠に用意した訳文を乗せる"
MENU = "指定した枠に用意した訳文を乗せる..."
FIELDS = ["box-x", "box-y", "box-w", "box-h", "translated-text", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーに乗せる", "write": "書き出す"}


def _font():
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold") or Gimp.context_get_font()
    if font is None:
        raise ERR("文字を置くフォントが見つかりませんでした")
    return font


def _fit_text(image, text, bw, bh, font):
    probe = Gimp.Image.new(max(bw + 40, 200), max(bh + 40, 200), Gimp.ImageBaseType.RGB)
    try:
        start = min(32, max(10, bh - 4))
        for sz in range(start, 9, -2):
            tl = Gimp.TextLayer.new(probe, text, font, float(sz), Gimp.Unit.pixel())
            probe.insert_layer(tl, None, 0)
            tw, th = tl.get_width(), tl.get_height()
            if tw <= bw - 4 and th <= bh - 4:
                return sz, tw, th
        raise ERR("枠が小さすぎて、用意した訳文が収まりません")
    finally:
        probe.delete()


def _apply_group(image, layer, patch, w, h, bx, by, bw, bh, text, sz, tw, th, rgb, font):
    group = Gimp.GroupLayer.new(image, "訳文の差し替え")
    image.insert_layer(group, layer.get_parent(), image.get_item_position(layer))
    pl = Gimp.Layer.new(image, "枠の覆い", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    image.insert_layer(pl, group, 0)
    buf = pl.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, patch)
    buf.flush()
    pl.update(0, 0, w, h)
    tl = Gimp.TextLayer.new(image, text, font, float(sz), Gimp.Unit.pixel())
    tl.set_name("訳文")
    image.insert_layer(tl, group, 0)
    tl.set_color(Gegl.Color.new(B.text_color_for(rgb)))
    tl.set_offsets(bx + max(0, (bw - tw) // 2), by + max(0, (bh - th) // 2))
    return group


def work(image, drawables, g):
    B.refuse_real_model(None)
    layer = one_layer(drawables, ERR)
    w, h, data = read_layer(layer, B.check_size)
    bx, by, bw, bh = B.check_box(w, h, g("box-x"), g("box-y"), g("box-w"), g("box-h"))
    text = B.check_translated(g("translated-text"))
    font = _font()
    sz, tw, th = _fit_text(image, text, bw, bh, font)
    patch, rgb = B.make_patch(data, w, h, bx, by, bw, bh)
    lines = [B.describe(bx, by, bw, bh, rgb), B.NOTE]
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        _apply_group(image, layer, patch, w, h, bx, by, bw, bh, text, sz, tw, th, rgb, font)
        lines.append("「訳文の差し替え」を足しました。元の画素は変えていません。OCR も自動翻訳も動かしていません")
        return [], lines
    if mode == "write":
        tmp = image.duplicate()
        try:
            pos = image.get_item_position(layer) if layer.get_parent() is None else 0
            tlayer = tmp.get_layers()[pos if pos < len(tmp.get_layers()) else 0]
            _apply_group(tmp, tlayer, patch, w, h, bx, by, bw, bh, text, sz, tw, th, rgb, font)
            vis = Gimp.Layer.new_from_visible(tmp, tmp, "書き出し")
            tmp.insert_layer(vis, None, 0)
            out_data = bytes(vis.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        finally:
            tmp.delete()
        target = write_png(g("output-folder"), "bantext.png", out_data, w, h, ERR)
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
        procedure.add_int_argument("box-x", "枠の左", None, 0, 4000, 20, rw)
        procedure.add_int_argument("box-y", "枠の上", None, 0, 4000, 20, rw)
        procedure.add_int_argument("box-w", "枠の幅", None, 8, 4000, 120, rw)
        procedure.add_int_argument("box-h", "枠の高さ", None, 8, 4000, 40, rw)
        procedure.add_string_argument("translated-text", "用意した訳文", None, "SALE", rw)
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
