#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-60：和柄（麻の葉・青海波・市松）を数式で描く

すること
- 選んだ柄を、色と大きさを決めて、つなぎ目のないタイル 1 枚に描く（線と円は GIMP がアンチエイリアスつきで描く）
- タイルを並べた見本の画像（既定 1200×630）も作る
- 最初は「見るだけ」。「作って書き出す」にすると、保存先のフォルダの直下に
  wagara-asanoha-tile-96x166.png と wagara-asanoha-1200x630.png を書く（上書きしない）

セキュリティと決まり
- 大きさ・線の太さ・輪の数・見本の大きさには上限がある。色は #RRGGBB だけ
- 同じ名前があれば別の名前にする。開いている画像は使わない・変えない（T05）
- PNG には Exif・XMP・文字の情報を入れない。ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, wagara as W
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-wagara"
PLUG_IN_BINARY = "gpm-wagara"
FIELDS = ["pattern", "size", "line-width", "rings", "color", "background", "width", "height", "output-folder", "mode"]


def new_image(data, w, h, name):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), W.FMT, data)
    buf.flush()
    layer.update(0, 0, w, h)
    return img


def save(img, dst, name):
    target = export.reserve_output(dst, name)
    try:
        gimp_io.export_image(img, target, "png")
    except Exception:
        export.release_output(target)
        raise
    return target


def make(pattern, size, line, rings, fg, bg, w, h, out_dir, mode):
    if mode not in W.MODES:
        raise W.WagaraError("することの選び方がちがいます")
    W.check_pattern(pattern)
    W.check_line(line)
    W.check_rings(rings)
    w, h = W.check_canvas(w, h)
    out = [W.describe(pattern, size, w, h, fg, bg)]
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise W.WagaraError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    tw, th = W.tile_size(pattern, size)
    tile_name, sample_name = W.file_names(pattern, size, w, h)
    tile = W.draw(pattern, size, line, rings, fg, bg)
    try:
        pixels = W.read_rows(tile, 0, th)
        written = [save(tile, dst, tile_name)]
    finally:
        tile.delete()
    sample = new_image(W.tile_canvas(pixels, tw, th, w, h), w, h, "見本")
    try:
        written.append(save(sample, dst, sample_name))
    finally:
        sample.delete()
    return written, out + [f"→ {t.name}" for t in written]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "和柄", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(g("pattern"), g("size"), g("line-width"), g("rings"), g("color"), g("background"),
                            g("width"), g("height"), gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Wagara(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("和柄のタイル（麻の葉・青海波・市松）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("和柄を数式で描いて、つなぎ目のないタイルと見本の画像を作ります",
                                    "最初は見るだけです。書き出すときは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        pat = Gimp.Choice.new()
        for i, (k, label) in enumerate(W.PATTERNS.items()):
            pat.add(k, i, label, "")
        procedure.add_choice_argument("pattern", "柄", None, pat, "asanoha", rw)
        procedure.add_int_argument("size", "柄の大きさ（タイルの横幅・画素）", None, W.SIZE[0], W.SIZE[1], 96, rw)
        procedure.add_int_argument("line-width", "線の太さ（麻の葉）", None, W.LINE[0], W.LINE[1], 2, rw)
        procedure.add_int_argument("rings", "輪の数（青海波）", None, W.RINGS[0], W.RINGS[1], 3, rw)
        procedure.add_string_argument("color", "柄の色（#RRGGBB）", None, "#1F3A5F", rw)
        procedure.add_string_argument("background", "地の色（#RRGGBB）", None, "#F4EFE6", rw)
        procedure.add_int_argument("width", "見本の横幅", None, W.CANVAS[0], W.CANVAS[1], 1200, rw)
        procedure.add_int_argument("height", "見本の高さ", None, W.CANVAS[0], W.CANVAS[1], 630, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(W.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出した枚数", None, 0, 2, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Wagara.__gtype__, sys.argv)
