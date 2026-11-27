#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-58：2 枚のレイヤーの画素差とテスト設定メモを作る（別の GIMP は起動しない）。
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


from gpm_core import diffspec as DS

PROC = "plug-in-gpm-diffspec"
PLUG_IN_BINARY = "gpm-diffspec"
ERR = DS.DiffSpecError
DIALOG = "2 枚のレイヤーの画素差とテストメモを作る"
MENU = "2 枚のレイヤーの画素差とテストメモを作る..."
FIELDS = ["test-label", "tolerance", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "差分レイヤーを置く", "write": "差分 PNG とメモを書く"}


def work(image, drawables, g):
    DS.refuse_real_model(None)
    layer = one_layer(drawables, ERR)
    base = layer_below(image, layer, ERR, "比べる相手のレイヤー")
    w, h, buf_b = read_layer(layer, lambda lw, lh: None if lw * lh <= DS.MAX_PIXELS else (_ for _ in ()).throw(ERR("画像が大きすぎます")))
    bw, bh, buf_a = read_layer(base, lambda lw, lh: None if lw * lh <= DS.MAX_PIXELS else (_ for _ in ()).throw(ERR("画像が大きすぎます")))
    if (bw, bh) != (w, h):
        raise ERR("2 枚のレイヤーの大きさをそろえてください")
    info, diff_buf = DS.compare_rgba(buf_a, buf_b, w, h, tol=g("tolerance"))
    lines = DS.describe(info)
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        add_layer(image, layer, "差分（見本）", diff_buf, w, h)
        lines.append("「差分（見本）」を足しました。元の画素は変えていません。別の GIMP は起動していません")
        return [], lines
    if mode == "write":
        out_p = gimp_io.gfile_to_path(g("output-folder"))
        if out_p is None:
            raise ERR("保存先のフォルダを選んでください")
        if out_p.is_symlink():
            raise ERR("保存先のフォルダは、リンクではない、ふつうのフォルダを選んでください")
        dst = chosen_base(out_p)
        png_t = write_png(g("output-folder"), "diffspec.png", diff_buf, w, h, ERR)
        plan_t = export.reserve_output(dst, "diffspec-plan.txt")
        try:
            plan_t.write_text(DS.build_plan_text(g("test-label"), info), encoding="utf-8")
        except Exception:
            export.release_output(plan_t)
            raise
        lines.append("→ " + png_t.name + " / " + plan_t.name)
        return [png_t, plan_t], lines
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
        procedure.add_string_argument("test-label", "テスト名", None, "sample", rw)
        procedure.add_int_argument("tolerance", "許す色の差", None, 0, 20, 2, rw)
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
