#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-16：ピクセルアートの整数倍拡大と、色の数の制限

すること
- 開いている画像の「見えている状態」をコピーして、新しい画像を作る（元の画像は変えない）
- 整数倍だけで拡大する。補間は「なし」（最近傍補間、InterpolationType.NONE。ドットがにじまない）
- 選ぶと、色の数を決めて減らすか、パレット（.gpl）の色だけにする（ディザなしが最初の値）
- 保存先を選ぶと、PNG を書き出す（JPEG は選べない。色がにじむため）

セキュリティと決まり
- 元の絵は長い辺 1024px まで。倍率は 1〜16。できる画像の大きさも作る前に確かめる（T03）
- パレットのファイルは、選んだ1つだけを、自分で読む。64KB・2000行・256色まで。リンクは読まない（T01・T07）
- 読んだ色で一時的なパレットを作り、使い終わったら必ず消す（GIMP のパレット一覧に残さない）
- 書き出しは保存先の直下に、上書きせずに書く。メタデータは入れない（T04・T05・T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import secrets
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import export, gimp_io, pixel

PLUG_IN_PROC = "plug-in-gpm-pixel-art"
PLUG_IN_BINARY = "gpm-pixel-art"


def scale_nearest(img, w, h):
    """補間「なし」（最近傍補間、InterpolationType.NONE）で拡大する。

    Image.scale は context の補間設定を使う。設定を変えないときの最初の値はキュービック。
    """
    Gimp.context_push()
    try:
        Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
        img.scale(w, h)
    finally:
        Gimp.context_pop()


def reduce_colors(img, mode, max_colors, colors, dither):
    """色の数を減らす。mode: none / count / palette。"""
    if mode == "none":
        return
    d = Gimp.ConvertDitherType.FS if dither else Gimp.ConvertDitherType.NONE
    if mode == "count":
        img.convert_indexed(d, Gimp.ConvertPaletteType.GENERATE, max_colors, False, True, "")
        return
    name = "gpm-pixel-art-" + secrets.token_hex(4)      # ほかのパレットと名前がぶつからないように
    pal = Gimp.Palette.new(name)
    try:
        for rgb in colors:
            pal.add_entry(None, Gegl.Color.new(pixel.hex_color(rgb)))
        if not img.convert_indexed(d, Gimp.ConvertPaletteType.CUSTOM, 0, False, False, pal.get_name()):
            raise ValueError("パレットの色に変えられませんでした")
    finally:
        pal.delete()                                      # 一時的なパレットは、必ず消す


def make_pixel_art(src_img, scale, fit, mode, max_colors, palette_file, dither):
    colors = None
    if mode == "palette":
        if palette_file is None:
            raise ValueError("パレットのファイルを選んでください")
        colors = pixel.read_gpl_file(palette_file)
    s, w, h = pixel.integer_scale(src_img.get_width(), src_img.get_height(), scale, fit)
    img = gimp_io.visible_copy(src_img, "png")
    try:
        img.undo_disable()
        reduce_colors(img, mode, max_colors, colors, dither)    # 小さいうちに減らす（計算が少ない）
        scale_nearest(img, w, h)
        img.get_layers()[0].set_name(f"ドット絵 ×{s}")
        img.undo_enable()
        return img, s
    except Exception:
        img.delete()
        raise


def export_png(img, out_dir, stem):
    out_dir = export.check_out_dir(out_dir)
    out = export.reserve_output(out_dir, export.output_name(Path(stem), "png"))
    try:
        gimp_io.strip_metadata(img)
        gimp_io.export_image(img, out, "png")
    except Exception:
        export.release_output(out)
        raise
    return out


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ピクセルアートの拡大",
                                   ["scale", "fit-long-edge", "colors-mode", "max-colors", "palette-file",
                                    "dither", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        img, s = make_pixel_art(image, config.get_property("scale"), config.get_property("fit-long-edge"),
                                config.get_property("colors-mode"), config.get_property("max-colors"),
                                gimp_io.gfile_to_path(config.get_property("palette-file")),
                                config.get_property("dither"))
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        out = None
        if out_dir is not None:
            src = gimp_io.source_path(image)
            stem = (src.stem if src else "pixel-art") + f"_x{s}"
            out = export_png(img, out_dir, stem)
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    Gimp.message(f"{s} 倍にしました" + (f"：{out.name}" if out else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    return rv


class PixelArt(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("ピクセルアートの拡大...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("ドット絵を、にじませずに整数倍に拡大した新しい画像を作ります",
                                    "色の数を減らすことも、パレット（.gpl）の色だけにすることもできます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("scale", "倍率（整数）", None, 1, pixel.MAX_SCALE, 4,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("fit-long-edge", "長い辺の上限（px。0 なら倍率どおり）", None, 0, 16384, 0,
                                   GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        mode.add("none", 0, "そのまま", "")
        mode.add("count", 1, "色の数を決める", "")
        mode.add("palette", 2, "パレットの色だけにする", "")
        procedure.add_choice_argument("colors-mode", "色", None, mode, "none", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("max-colors", "色の数（2〜256）", None, 2, 256, 16,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("palette-file", "パレット（.gpl）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dither", "ディザ（点を混ぜて中間の色に見せる）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先（空なら書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(PixelArt.__gtype__, sys.argv)
