#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-17：入稿前チェック（Photoshop で入稿の前に見る項目を、一覧にする）

すること
- 仕上がりの大きさ（A4・B5・A3・B4・はがき・名刺）と塗り足しから、実際の解像度を出す
- 塗り足しの帯が白いまま・透明なところがないかを見る
- 総インキ量を、選んだ CMYK のプロファイルで測る（選ばなければ測らない）
- 結果を ○・△・×・－ で一覧にする。画像は変えない（複製で読んで、すぐ消す）

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 結果は目安。「合格」とは言わない
- プロファイルのファイルは CMYK のものだけ使う。ファイルには何も書かない
"""
import struct
import sys
from array import array

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
gi.require_version('Babl', '0.1')
from gi.repository import Babl, Gegl, Gimp, GLib, GObject, Gio

from gpm_core import gimp_io, preflight

PLUG_IN_PROC = "plug-in-gpm-preflight"
PLUG_IN_BINARY = "gpm-preflight"
FIELDS = ["paper-size", "bleed-mm", "min-ppi", "tac-limit", "cmyk-profile"]


def cmyk_converter(profile):
    """sRGB の 3 バイト → C・M・Y・K（0〜1）。GEGL の色で、プロファイルの空間に直す。"""
    space = profile.get_space(Gimp.ColorRenderingIntent.RELATIVE_COLORIMETRIC)
    fmt_cmyk = Babl.format_with_space("CMYK float", space)
    fmt_rgb = Babl.format("R'G'B' u8")
    color = Gegl.Color.new("black")

    def to_cmyk(rgb):
        color.set_bytes(fmt_rgb, GLib.Bytes.new(bytes(rgb)))
        return struct.unpack("<4f", bytes(color.get_bytes(fmt_cmyk).get_data()))
    return to_cmyk


def pick_profile(image, gfile):
    """選んだファイル、なければ画像のソフトプルーフのプロファイル（CMYK のときだけ）。"""
    if gfile is not None and gimp_io.gfile_to_path(gfile) is not None:
        try:
            prof = Gimp.ColorProfile.new_from_file(gfile)
        except Exception:
            prof = None
        if prof is None:
            raise preflight.PreflightError("ICC のプロファイルとして読めません。印刷所が配っている .icc・.icm を選んでください")
        if not prof.is_cmyk():
            raise preflight.PreflightError(f"CMYK のプロファイルではありません（{prof.get_label()}）。CMYK のものを選んでください")
        return prof
    sim = image.get_simulation_profile()
    if sim is not None and sim.is_cmyk():
        return sim
    return None


def visible_pixels(image):
    """見えているものを 1 枚にまとめた、R'G'B'A u8 の画素（4 バイトずつの整数）。"""
    w, h = image.get_width(), image.get_height()
    dup = image.duplicate()
    try:
        if not any(l.get_visible() for l in dup.get_layers()):
            raise preflight.PreflightError("見えているレイヤーがありません")
        layer = dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        raw = layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    finally:
        dup.delete()
    px = array("I")
    px.frombytes(bytes(raw))
    if sys.byteorder != "little":
        px.byteswap()
    return px


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "入稿前チェック", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        w, h = image.get_width(), image.get_height()
        preflight.check_pixels(w, h)
        prof = pick_profile(image, g("cmyk-profile"))           # 読む前に、全部を確かめる
        _ok, xres, _yres = image.get_resolution()
        items, band = preflight.size_items(g("paper-size"), w, h, xres, g("bleed-mm"), g("min-ppi"))
        rgb_prof = image.get_color_profile()
        items.append(preflight.profile_item(rgb_prof.get_label() if rgb_prof else None))
        px = visible_pixels(image)
        items += preflight.edge_items(px, w, h, band)
        hist = preflight.histogram(px)
        items += preflight.tac_items(hist, cmyk_converter(prof) if prof else None, g("tac-limit"),
                                     prof.get_label() if prof else "")
        lines = [f"入稿前チェック（{w}×{h}）：{preflight.summary(items)}"] + preflight.lines(items)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Preflight(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_image_types("*")
        procedure.set_menu_label("入稿前チェック...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("解像度・塗り足し・透明・総インキ量を、一覧にして見せます（目安）",
                                    "画像は変えません。ファイルにも書きません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        sizes = Gimp.Choice.new()
        for i, (k, (label, wmm, hmm)) in enumerate(preflight.SIZES.items()):
            sizes.add(k, i, f"{label}（{wmm:g}×{hmm:g}mm）", "")
        procedure.add_choice_argument("paper-size", "仕上がりの大きさ", None, sizes, "a4", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("bleed-mm", "塗り足し（mm）", None, 0.0, 5.0, 3.0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("min-ppi", "解像度の目安（ppi）", None, 150, 600, 350, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("tac-limit", "総インキ量の目安（%）", None, 200, 400, 300, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("cmyk-profile", "CMYK のプロファイル（印刷所の指定のもの）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Preflight.__gtype__, sys.argv)
