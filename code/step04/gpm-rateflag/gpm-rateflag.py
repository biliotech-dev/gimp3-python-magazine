#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-23：星と色の印を付ける（写真管理ソフトにはならない）

すること
- 星・色・採用の印を、画像とは別の ratings.csv に書く
- 見るだけ／表に書く
- 元の画像は変えない。写真管理ソフトにはならない
"""

import os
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

from gpm_core import rateflag as R

PROC = "plug-in-gpm-rateflag"
PLUG_IN_BINARY = "gpm-rateflag"
ERR = R.RateFlagError
DIALOG = "星と色の印を付ける"
MENU = "星と色の印を付ける..."
FIELDS = ["target-folder", "file-name", "star", "color", "pick", "mode"]
MODES = {"preview": "見るだけ（書き出さない）", "write": "表に書く"}
COLORS = {k: k for k in R.COLORS}
PICKS = {k: k for k in R.PICKS}
STARS = {str(i): str(i) + " つ" for i in R.STARS}


def _load(folder):
    p = folder / R.REPORT
    if p.is_symlink():
        raise ERR("表のファイルは、リンクではない、ふつうのファイルにしてください")
    if not p.is_file():
        return [], p
    return R.parse_rows(p.read_text(encoding="utf-8-sig")), p


def work(g):
    folder = R.check_dir(gimp_io.gfile_to_path(g("target-folder")))
    name = g("file-name") or ""
    star = int(g("star"))
    color = g("color")
    pick = g("pick")
    rows, path = _load(folder)
    rows = R.upsert(rows, name, star, color, pick)
    lines = R.describe(rows)
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "write":
        tmp = path.with_name(R.REPORT + ".tmp")
        if tmp.exists() or tmp.is_symlink():
            raise ERR("一時ファイルが残っています。消してからやり直してください")
        try:
            tmp.write_text(R.table(rows), encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            if tmp.is_file():
                tmp.unlink()
            raise
        lines.append("→ " + path.name + "（画像そのものには書いていません）")
        return [path], lines
    raise ERR("することの選び方がちがいます")


class Plugin(Gimp.PlugIn):
    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label(MENU)
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation(DIALOG, DIALOG, name)
        procedure.set_attribution("biliotech", "biliotech", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_file_argument("target-folder", "表を置くフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, rw)
        procedure.add_string_argument("file-name", "画像のファイル名（名前だけ）", None, "", rw)
        star = Gimp.Choice.new()
        for i, (k, label) in enumerate(STARS.items()):
            star.add(k, i, label, "")
        procedure.add_choice_argument("star", "星", None, star, "0", rw)
        color = Gimp.Choice.new()
        for i, (k, label) in enumerate(COLORS.items()):
            color.add(k, i, label, "")
        procedure.add_choice_argument("color", "色", None, color, "なし", rw)
        pick = Gimp.Choice.new()
        for i, (k, label) in enumerate(PICKS.items()):
            pick.add(k, i, label, "")
        procedure.add_choice_argument("pick", "選別", None, pick, "なし", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        return procedure


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, DIALOG, FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        written, lines = work(config.get_property)
        return finish(procedure, run_mode, written, lines)
    except Exception as e:
        return fail(procedure, e)


Gimp.main(Plugin.__gtype__, sys.argv)
