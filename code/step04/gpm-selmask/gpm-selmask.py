#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-4：選択範囲のふちを、トリマップと色の近さで整える（pymatting は使わない）

すること
- いまの選択範囲を核（確かな前景）と外側（確かな背景）に分け、間の未知の画素は色の近さで透明度を決める
- 最初は「見るだけ」。「選択範囲にする」で選択だけを変える。「マスクを書き出す」で、別のフォルダに PNG を書く

セキュリティと決まり
- pymatting も、外のライブラリも、AI のモデルも使わない
- 元の画素は変えない。選択範囲か、新しいマスクのファイルだけ
- リンクはたどらない。上書きしない。結果は目安（特に髪の毛の細いところ）
- ネットにつながない。外部コマンドを呼ばない
"""

import sys

import gi
gi.require_version("Gimp", "3.0")
gi.require_version("Gegl", "0.4")
from gi.repository import Gimp, GLib, GObject, Gegl, Gio

from gpm_core import export, gimp_io, selectai as S
from gpm_core.safety import chosen_base

FMT = "R'G'B'A u8"


def read_layer(layer):
    w, h = layer.get_width(), layer.get_height()
    S.check_size(w, h)
    data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    return w, h, data


def apply_sel(image, layer, mask, w, h):
    _ok, ox, oy = layer.get_offsets()
    chan = Gimp.Channel.new(image, "gpm-selectai（作業用）", image.get_width(), image.get_height(), 100,
                            Gegl.Color.new("black"))
    image.insert_channel(chan, None, 0)
    try:
        buf = chan.get_buffer()
        buf.set(Gegl.Rectangle.new(ox, oy, w, h), "Y u8", mask)
        buf.flush()
        image.select_item(Gimp.ChannelOps.REPLACE, chan)
    finally:
        image.remove_channel(chan)


def write_mask(folder, name, mask, w, h):
    if folder is None:
        raise S.SelectError("保存先のフォルダを選んでください")
    dst = chosen_base(folder)
    target = export.reserve_output(dst, name)
    try:
        target.write_bytes(S.mask_png(mask, w, h))
    except Exception:
        export.release_output(target)
        raise
    return target


def one_layer(drawables):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group() \
            or isinstance(drawables[0], Gimp.TextLayer):
        raise S.SelectError("ふつうのレイヤーを 1 つだけ選んでください")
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

PROC = "plug-in-gpm-selmask"
PLUG_IN_BINARY = "gpm-selmask"
FIELDS = ["inner", "outer", "output-folder", "mode"]
MODES = {"preview": "見るだけ", "apply": "選択範囲にする", "write": "マスクを書き出す"}


def current_mask(image, layer, w, h):
    _ok, ox, oy = layer.get_offsets()
    ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if not non_empty:
        raise S.SelectError("先に、整えたいところを選択範囲にしてください")
    mask = bytes(image.get_selection().get_buffer().get(
        Gegl.Rectangle.new(ox, oy, w, h), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))
    if S.counts(mask, w, h)[0] == 0:
        raise S.SelectError("選択範囲が、選んだレイヤーと重なっていません")
    return mask


def make(image, layer, inner, outer, out_dir, mode):
    S.refuse_real_model(None)
    if mode not in MODES:
        raise S.SelectError("することの選び方がちがいます")
    inner, outer = int(inner), int(outer)
    if not (0 <= inner <= 30 and 0 <= outer <= 30 and outer >= inner):
        raise S.SelectError("内側と外側の幅は、0〜30 で、外側は内側以上にしてください")
    w, h, data = read_layer(layer)
    rough = current_mask(image, layer, w, h)
    mask = S.refine_matte(data, rough, w, h, inner, outer)
    lines = S.describe_mask("選択のふちを整える", mask, w, h)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        apply_sel(image, layer, mask, w, h)
        lines.append("選択範囲にしました。元の画素は変えていません")
        return written, lines
    target = write_mask(out_dir, "refine-mask.png", mask, w, h)
    written.append(target)
    lines.append(f"→ {target.name}")
    return written, lines


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "選択のふちを整える", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables)
        image.undo_group_start()
        try:
            written, lines = make(image, layer, g("inner"), g("outer"),
                                  gimp_io.gfile_to_path(g("output-folder")), g("mode"))
        finally:
            image.undo_group_end()
    except Exception as e:
        return fail(procedure, e)
    return finish(procedure, run_mode, written, lines)


class SelMask(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("選択のふちを整える...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("いまの選択範囲のふちを、色の近さで整えます",
                                    "pymatting は使いません。結果は目安です。元の画素は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("inner", "核にする内側の幅（画素）", None, 0, 30, 2, rw)
        procedure.add_int_argument("outer", "背景とみなす外側の幅（画素）", None, 0, 30, 8, rw)
        procedure.add_file_argument("output-folder", "マスクの保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(SelMask.__gtype__, sys.argv)
