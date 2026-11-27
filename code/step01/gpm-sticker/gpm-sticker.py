#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-15：ステッカーの白フチ（背景が透明な絵のまわりに、白いフチをつける）

すること
- 開いている画像の「見えている状態」をコピーして、新しい画像を作る（元の画像は変えない）
- 透明度がしきい値より上のところを形として、決めた幅（mm）だけ太らせて、白いフチを塗る
- 白フチがキャンバスの端で切れないよう、まわりを広げてから作る
- 中の穴（ドーナツの真ん中など）を埋めるかを選べる
- 選ぶと、白フチの外側の線を「切り取り線」のパス（SVG）にもする
- 保存先を選ぶと、PNG（と SVG）を書き出す

セキュリティと決まり
- 新しい画像を作るだけで、開いている画像は変えない
- 幅・解像度・しきい値は範囲を決めて受け取る。画像の大きさも作る前に確かめる（T03）
- 書き出しは保存先の直下に、上書きせずに書く。メタデータは入れない（T04・T05・T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gio, GLib, GObject, Gegl

from gpm_core import export, gimp_io, paper, pixel, text

PLUG_IN_PROC = "plug-in-gpm-sticker"
PLUG_IN_BINARY = "gpm-sticker"
MIN_TRANSPARENT = 0.01               # 透明な画素が 1% もなければ、背景が透明な絵ではない


def image_dpi(img, asked):
    """白フチの mm を px に直す解像度。0 なら画像の解像度を使う。"""
    if asked:
        return paper.check_dpi(asked)
    ok, xres, yres = img.get_resolution()
    dpi = int(round(xres))
    if not paper.MIN_DPI <= dpi <= paper.MAX_DPI:
        raise ValueError(f"画像の解像度が {dpi}dpi です。解像度（dpi）を指定してください"
                         f"（{paper.MIN_DPI}〜{paper.MAX_DPI}）")
    return dpi


def alpha_bytes(layer, w, h):
    data = layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    return bytes(data[3::4])


def select_shape(img, layer, threshold):
    """透明度がしきい値以上のところだけを、選択範囲にする（かすかな影は入れない）。

    Gimp.Selection.sharpen は使わない。公式の説明では「127 より大きい画素を 255 にする」方法で、
    しきい値を選べないため。3.2.8 の実測では、透明度 55/255 以上が選ばれた。
    透明度 55 を見た目の明るさ（Y'）で読むと 128。公式の「127 より大きい」は、この尺度での話。
    """
    w, h = img.get_width(), img.get_height()
    alpha = alpha_bytes(layer, w, h)
    mask = pixel.mask_from_alpha(alpha, threshold)
    if mask.count(255) == 0:
        raise ValueError("しきい値より濃いところがありません")
    ch = Gimp.Channel.new(img, "形", w, h, 100.0, Gegl.Color.new("#000000"))
    img.insert_channel(ch, None, 0)
    buf = ch.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "Y' u8", mask)
    buf.flush()
    img.select_item(Gimp.ChannelOps.REPLACE, ch)
    img.remove_channel(ch)


def fill_holes(img):
    """選択範囲の中の穴を埋める。外側（左上の角）からつながっているところ以外を、選択に入れる。"""
    w, h = img.get_width(), img.get_height()
    tmp = Gimp.Layer.new(img, "穴を探す", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(tmp, None, 0)
    tmp.fill(Gimp.FillType.TRANSPARENT)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new("#000000"))
        tmp.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
        Gimp.context_set_sample_threshold(0.0)
        Gimp.context_set_sample_transparent(True)
        Gimp.context_set_sample_merged(False)
        img.select_contiguous_color(Gimp.ChannelOps.REPLACE, tmp, 0, 0)   # 角は、広げた余白なので必ず外側
        Gimp.Selection.invert(img)
    finally:
        Gimp.context_pop()
        img.remove_layer(tmp)


def make_sticker(src_img, border_mm, dpi_asked, threshold, holes, color):
    dpi = image_dpi(src_img, dpi_asked)
    b = paper.px(paper.check_mm("白フチの幅", border_mm, 0.5, 10), dpi)
    img = gimp_io.visible_copy(src_img, "png")          # 1枚にまとめたコピー（メタデータなし）
    try:
        img.undo_disable()
        art = img.get_layers()[0]
        if not art.has_alpha():
            art.add_alpha()
        alpha = alpha_bytes(art, img.get_width(), img.get_height())    # 広げる前に確かめる
        if pixel.transparency_ratio(alpha) < MIN_TRANSPARENT:
            raise ValueError("背景が透明な絵ではありません（白い背景などを消してから使ってください）")
        pad = pixel.sticker_pad(b)
        w, h = img.get_width() + 2 * pad, img.get_height() + 2 * pad
        gimp_io.check_image_size(w, h)
        img.resize(w, h, pad, pad)
        art.resize_to_image_size()
        art.set_name("絵")
        img.set_resolution(dpi, dpi)
        img.set_unit(Gimp.Unit.mm())                     # 切り取り線の SVG を mm で書くため
        select_shape(img, art, threshold)
        Gimp.Selection.grow(img, b)                      # 丸く太らせる（3.2.8 で確認）
        if holes:
            fill_holes(img)
        edge = Gimp.Layer.new(img, "白フチ", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(edge, None, 1)                  # 絵の下
        edge.fill(Gimp.FillType.TRANSPARENT)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            edge.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        img.undo_enable()
        return img, b, dpi
    except Exception:
        img.delete()
        raise


def make_cut_path(img):
    """白フチの外側の線を、パス「切り取り線」にする。"""
    img.select_item(Gimp.ChannelOps.REPLACE, next(l for l in img.get_layers() if l.get_name() == "白フチ"))
    proc = Gimp.get_pdb().lookup_procedure("plug-in-sel2path")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    result = proc.run(cfg)
    Gimp.Selection.none(img)
    if result.index(0) != Gimp.PDBStatusType.SUCCESS or not img.get_paths():
        raise ValueError("切り取り線を作れませんでした")
    path = img.get_paths()[0]
    path.set_name("切り取り線")
    return path


def export_files(img, out_dir, stem, path):
    out_dir = export.check_out_dir(out_dir)
    png = export.reserve_output(out_dir, export.output_name(Path(stem + "-sticker"), "png"))
    svg = None
    dup = None
    try:
        dup = gimp_io.visible_copy(img, "png")
        gimp_io.export_image(dup, png, "png")
        if path is not None:
            svg = export.reserve_output(out_dir, stem + "-cut.svg")
            if not img.export_path_to_file(Gio.File.new_for_path(str(svg)), path):
                raise gimp_io.ExportError("切り取り線を書き出せませんでした")
    except Exception:
        export.release_output(png)
        if svg is not None:
            export.release_output(svg)
        raise
    finally:
        if dup is not None:
            dup.delete()
    return png, svg


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ステッカーの白フチ",
                                   ["border-mm", "dpi", "alpha-threshold", "fill-holes", "color",
                                    "cut-path", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        color = text.check_color(config.get_property("color"))
        img, b, dpi = make_sticker(image, config.get_property("border-mm"), config.get_property("dpi"),
                                   config.get_property("alpha-threshold"),
                                   config.get_property("fill-holes"), color)
        path = make_cut_path(img) if config.get_property("cut-path") else None
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        out = None
        if out_dir is not None:
            src = gimp_io.source_path(image)
            stem = export.output_name(src, "png")[:-4] if src else "sticker"
            out, _svg = export_files(img, out_dir, stem, path)
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    Gimp.message(f"白フチ {b}px（{dpi}dpi）をつけました" + (f"：{out.name}" if out else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    return rv


class Sticker(Gimp.PlugIn):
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
        procedure.set_menu_label("ステッカーの白フチ...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("背景が透明な絵のまわりに、白いフチをつけた新しい画像を作ります",
                                    "開いている画像は変えません。切り取り線のパスも作れます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_double_argument("border-mm", "白フチの幅（mm）", None, 0.5, 10.0, 2.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("dpi", "解像度（dpi。0 なら画像の解像度）", None, 0, paper.MAX_DPI, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("alpha-threshold", "形に入れる濃さ（1〜255。128 で半分）", None, 1, 255, 128,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("fill-holes", "中の穴を埋める", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "フチの色（#RRGGBB）", None, "#FFFFFF",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("cut-path", "切り取り線のパス（SVG）も作る", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先（空なら書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Sticker.__gtype__, sys.argv)
