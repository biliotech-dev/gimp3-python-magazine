#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-2：囲む・クリックで、色の違いから物の選択範囲を作る（AI のモデルは使わない）

すること
- 「囲む」：いまの選択範囲の四角の中で、ふちの色から離れた画素を残す
- 「クリック」：指定した位置の色に近い、つながっている画素を残す
- 最初は「見るだけ」。「選択範囲にする」で選択だけを変える。「マスクを書き出す」で、別のフォルダに PNG を書く

セキュリティと決まり
- AI のモデルは動かさない。モデルのファイルも、その場で取ることも、ネットに画像を送ることもない
  （GPM_AI_ALLOW_REAL_CALLS を立てても開かない）
- 元の画素は変えない。選択範囲か、新しいマスクのファイルだけ
- リンクはたどらない。上書きしない。結果は目安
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

PROC = "plug-in-gpm-objselect"
PLUG_IN_BINARY = "gpm-objselect"
FIELDS = ["method", "click-x", "click-y", "output-folder", "mode"]
MODES = {"preview": "見るだけ", "apply": "選択範囲にする", "write": "マスクを書き出す"}
METHODS = {"box": "いまの選択の四角で囲む", "click": "クリックした位置から広げる"}


def current_box(image, layer, w, h):
    _ok, ox, oy = layer.get_offsets()
    ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if not non_empty:
        raise S.SelectError("先に、物のまわりを選択範囲で囲んでください")
    x = max(0, x1 - ox)
    y = max(0, y1 - oy)
    x2 = min(w, x2 - ox)
    y2 = min(h, y2 - oy)
    if x2 <= x or y2 <= y:
        raise S.SelectError("選択範囲が、選んだレイヤーと重なっていません")
    return x, y, x2 - x, y2 - y


def make(image, layer, method, click_x, click_y, out_dir, mode):
    S.refuse_real_model(None)
    if mode not in MODES:
        raise S.SelectError("することの選び方がちがいます")
    if method not in METHODS:
        raise S.SelectError("選び方の指定がちがいます")
    w, h, data = read_layer(layer)
    if method == "box":
        box = current_box(image, layer, w, h)
        mask = S.box_object_mask(data, w, h, box)
        title = "囲んで選ぶ"
    else:
        _ok, ox, oy = layer.get_offsets()
        mask = S.click_object_mask(data, w, h, int(click_x) - ox, int(click_y) - oy)
        title = "クリックして選ぶ"
    lines = S.describe_mask(title, mask, w, h)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        apply_sel(image, layer, mask, w, h)
        lines.append("選択範囲にしました。元の画素は変えていません")
        return written, lines
    target = write_mask(out_dir, "object-mask.png", mask, w, h)
    written.append(target)
    lines.append(f"→ {target.name}")
    return written, lines


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "物体を囲んで選ぶ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables)
        image.undo_group_start()
        try:
            written, lines = make(image, layer, g("method"), g("click-x"), g("click-y"),
                                  gimp_io.gfile_to_path(g("output-folder")), g("mode"))
        finally:
            image.undo_group_end()
    except Exception as e:
        return fail(procedure, e)
    return finish(procedure, run_mode, written, lines)


class ObjSelect(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("物体を囲んで選ぶ...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("囲みやクリックから、色の違いで物の選択範囲を作ります",
                                    "AI のモデルは使いません。結果は目安です。元の画素は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        method = Gimp.Choice.new()
        for i, (k, label) in enumerate(METHODS.items()):
            method.add(k, i, label, "")
        procedure.add_choice_argument("method", "選び方", None, method, "box", rw)
        procedure.add_int_argument("click-x", "クリックの横位置（画像の座標）", None, 0, 100000, 0, rw)
        procedure.add_int_argument("click-y", "クリックの縦位置（画像の座標）", None, 0, 100000, 0, rw)
        procedure.add_file_argument("output-folder", "マスクの保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(ObjSelect.__gtype__, sys.argv)
