#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-3：上からつながった空を選び、手元の画像で置き換える（AI のモデルは使わない）

すること
- 画像の上の辺からつながっている、空らしい色だけを選ぶ（下の青い服は入れない）
- 最初は「見るだけ」。「選択範囲にする」で選択だけを変える
- 「手元の画像で置き換える」は、選んだ手元の画像を新しいレイヤーにし、空のところだけ見えるマスクを付ける

セキュリティと決まり
- AI のモデルは動かさない。モデルをその場で取ることも、ネットに画像を送ることもない
- 置き換えの画像は、リンクではない手元のファイルだけ。URL からは取らない
- 元の画素は変えない。新しいレイヤーとマスクだけを足す
- 上書きしない。結果は目安。空の写真の権利は、使う人が確かめる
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

PROC = "plug-in-gpm-sky"
PLUG_IN_BINARY = "gpm-sky"
FIELDS = ["sky-file", "mode"]
MODES = {"preview": "見るだけ", "apply": "選択範囲にする", "replace": "手元の画像で置き換える"}


def add_sky_layer(image, layer, sky_path, mask, w, h):
    path = S.check_local_file(sky_path, "空の画像")
    sky_img, _info = gimp_io.open_checked(path, max_pixels=S.MAX_PIXELS, max_side=S.MAX_SIDE)
    try:
        gimp_io.scale_to(sky_img, w, h)
        new = Gimp.Layer.new_from_visible(sky_img, image, "空（置き換え）")
    finally:
        sky_img.delete()
    _ok, ox, oy = layer.get_offsets()
    image.insert_layer(new, layer.get_parent(), image.get_item_position(layer))
    new.set_offsets(ox, oy)
    m = new.create_mask(Gimp.AddMaskType.BLACK)
    new.add_mask(m)
    buf = m.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "Y u8", mask)
    buf.flush()
    new.update(0, 0, w, h)
    return new


def make(image, layer, sky_path, mode):
    S.refuse_real_model(None)
    if mode not in MODES:
        raise S.SelectError("することの選び方がちがいます")
    w, h, data = read_layer(layer)
    mask = S.sky_mask(data, w, h)
    n, _box = S.counts(mask, w, h)
    if n == 0:
        raise S.SelectError("上からつながった、空らしい色のところが見つかりませんでした")
    lines = S.describe_mask("空を選ぶ", mask, w, h)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        apply_sel(image, layer, mask, w, h)
        lines.append("選択範囲にしました。元の画素は変えていません")
        return written, lines
    new = add_sky_layer(image, layer, sky_path, mask, w, h)
    lines.append(f"「{new.get_name()}」を足しました。元のレイヤーは変えていません")
    lines.append("置き換えた空の写真の権利は、使う人が確かめてください")
    return written, lines


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "空を選ぶ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables)
        image.undo_group_start()
        try:
            written, lines = make(image, layer, gimp_io.gfile_to_path(g("sky-file")), g("mode"))
        finally:
            image.undo_group_end()
    except Exception as e:
        return fail(procedure, e)
    return finish(procedure, run_mode, written, lines)


class SkyPlug(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("空を選ぶ...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("上からつながった空を選び、手元の画像で置き換えられます",
                                    "AI のモデルは使いません。ネットからは取りません。結果は目安です。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_file_argument("sky-file", "置き換える空の画像（手元のファイル）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(SkyPlug.__gtype__, sys.argv)
