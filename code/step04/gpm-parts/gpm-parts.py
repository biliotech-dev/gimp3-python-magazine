#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ4-5：髪・肌・服を、色の目安で分けて選ぶ（人物のモデルは使わない）

すること
- テストの絵向けの色の目安で、髪・肌・服のマスクを分ける
- 最初は「見るだけ」（3 つの範囲を一覧にする）
- 「選択範囲にする」は、選んだ部位だけを選択にする
- 「マスクを書き出す」は、別のフォルダに 3 枚の PNG を書く（上書きしない）

セキュリティと決まり
- 人物や顔のモデルは動かさない。モデルをその場で取ることも、ネットに画像を送ることもない
- 写真に写っている人の権利と、送り先は、使う人が確かめる（このツールは画像を送らない）
- 元の画素は変えない。結果は目安。実写の人物では、色が同じ部位にまとまらないことがある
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

PROC = "plug-in-gpm-parts"
PLUG_IN_BINARY = "gpm-parts"
FIELDS = ["part", "output-folder", "mode"]
MODES = {"preview": "見るだけ", "apply": "選択範囲にする", "write": "マスクを書き出す"}


def make(image, layer, part, out_dir, mode):
    S.refuse_real_model(None)
    if mode not in MODES:
        raise S.SelectError("することの選び方がちがいます")
    if part not in S.PARTS:
        raise S.SelectError("部位の選び方がちがいます")
    w, h, data = read_layer(layer)
    parts = S.parts_masks(data, w, h)
    lines = []
    for k in S.PARTS:
        lines.extend(S.describe_mask(S.PART_LABELS[k], parts[k], w, h))
        # describe_mask already appends NOTE each time; keep first NOTE only below
    # describe_mask adds NOTE per part; collapse to one NOTE at the end
    lines = [ln for ln in lines if ln != S.NOTE]
    if not any(S.counts(parts[k], w, h)[0] for k in S.PARTS):
        raise S.SelectError("髪・肌・服らしい色のところが見つかりませんでした")
    lines.append(S.NOTE)
    written = []
    if mode == "preview":
        return written, lines
    if mode == "apply":
        apply_sel(image, layer, parts[part], w, h)
        lines.append(f"「{S.PART_LABELS[part]}」を選択範囲にしました。元の画素は変えていません")
        return written, lines
    for k in S.PARTS:
        target = write_mask(out_dir, f"{k}-mask.png", parts[k], w, h)
        written.append(target)
        lines.append(f"→ {target.name}")
    return written, lines


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "髪・肌・服を選ぶ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layer = one_layer(drawables)
        image.undo_group_start()
        try:
            written, lines = make(image, layer, g("part"), gimp_io.gfile_to_path(g("output-folder")), g("mode"))
        finally:
            image.undo_group_end()
    except Exception as e:
        return fail(procedure, e)
    return finish(procedure, run_mode, written, lines)


class PartsPlug(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("髪・肌・服を選ぶ...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("髪・肌・服を、色の目安で分けて選びます",
                                    "人物のモデルは使いません。結果は目安です。元の画素は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        part = Gimp.Choice.new()
        for i, k in enumerate(S.PARTS):
            part.add(k, i, S.PART_LABELS[k], "")
        procedure.add_choice_argument("part", "選択にする部位", None, part, "hair", rw)
        procedure.add_file_argument("output-folder", "マスクの保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 20, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(PartsPlug.__gtype__, sys.argv)
