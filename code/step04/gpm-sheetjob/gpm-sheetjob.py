#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-48：書き出した CSV の行から見本画像を並べ、結果の CSV を別に書く（スプレッドシート API は使わない）。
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


from gpm_core import ledger, sheetjob as SH

PROC = "plug-in-gpm-sheetjob"
PLUG_IN_BINARY = "gpm-sheetjob"
ERR = SH.SheetJobError
DIALOG = "CSV の行から画像と結果 CSV を作る"
MENU = "CSV の行から画像と結果 CSV を作る..."
FIELDS = ["csv-file", "mode", "output-folder"]
MODES = {"preview": "見るだけ", "apply": "新しいレイヤーに並べる", "write": "画像と結果 CSV を書き出す"}


def _font():
    return Gimp.Font.get_by_name("Noto Sans CJK JP Bold") or Gimp.context_get_font()


def _render_group(image, items):
    group = Gimp.GroupLayer.new(image, "CSVからの見本")
    image.insert_layer(group, None, 0)
    font = _font()
    for idx, it in enumerate(items):
        y = 12 + idx * 34
        gimp_io.add_rect_layer(image, group, f"帯_{it['row']}", 12, y, 220, 28, it["color"])
        if font is not None:
            tl = Gimp.TextLayer.new(image, it["title"], font, 14.0, Gimp.Unit.pixel())
            tl.set_name(f"題_{it['row']}")
            image.insert_layer(tl, group, 0)
            tl.set_color(Gegl.Color.new("#FFFFFF"))
            tl.set_offsets(20, y + 5)
    return group


def work(image, drawables, g):
    SH.refuse_real_model(None)
    csv_path = gimp_io.gfile_to_path(g("csv-file"))
    if csv_path is None:
        raise ERR("読み込む CSV ファイルを選んでください")
    items = SH.load_rows(csv_path)
    lines = SH.describe(items)
    mode = g("mode")
    if mode == "preview":
        return [], lines
    if mode == "apply":
        _render_group(image, items)
        lines.append("「CSVからの見本」を足しました。元の CSV も元の画素も変えていません")
        return [], lines
    if mode == "write":
        out = gimp_io.gfile_to_path(g("output-folder"))
        if out is None:
            raise ERR("保存先のフォルダを選んでください")
        dst = chosen_base(g("output-folder"))
        written = []
        tmp = image.duplicate()
        try:
            _render_group(tmp, items)
            vis = Gimp.Layer.new_from_visible(tmp, tmp, "書き出し")
            tmp.insert_layer(vis, None, 0)
            w, h = tmp.get_width(), tmp.get_height()
            out_data = bytes(vis.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        finally:
            tmp.delete()
        png_t = write_png(g("output-folder"), "sheetjob.png", out_data, w, h, ERR)
        written.append(png_t)
        csv_t = export.reserve_output(dst, "sheetjob-out.csv")
        try:
            csv_t.write_text(ledger.report_csv(SH.result_csv_rows(items)), encoding="utf-8")
        except Exception:
            export.release_output(csv_t)
            raise
        written.append(csv_t)
        lines.append("→ " + png_t.name + " / " + csv_t.name)
        return written, lines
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
        procedure.add_file_argument("csv-file", "読み込む CSV（手元）", None,
                                    Gimp.FileChooserAction.OPEN, False, None, rw)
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
