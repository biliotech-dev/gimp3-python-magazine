#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-61：写真から配色パレット（代表の色）を作る

すること
- 開いている画像の「見えている状態」のコピーを 480×480 に収まるように縮め、代表の色を 2〜12 色取り出す
  （メディアンカット。似た色はまとめる。ほぼ透明な画素は数えない）
- 最初は「見るだけ」で、色と割合を出す。「作って書き出す」にすると、保存先のフォルダの直下に
  色見本の画像 palette-6.png と、GIMP のパレットのファイル palette-6.gpl を書く（上書きしない）

セキュリティと決まり
- AI ではない。外のライブラリ（numpy など）も入れない（T02）。ネットにつながない。外部コマンドを呼ばない
- 開いている画像は変えない。コピーを作って読み、すぐ消す（T05）
- パレットの名前は 1 行の文字だけ（改行・見えない文字を断る）。.gpl に別の行を差しこませない
- 結果の文には、色と割合とファイルの名前だけを出す。画像の中身や場所は出さない
- PNG には Exif・XMP・文字の情報を入れない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, palette as P, text
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-palette"
PLUG_IN_BINARY = "gpm-palette"
FIELDS = ["count", "order", "name", "font", "output-folder", "mode"]
FMT = "R'G'B'A u8"
FONT = "Noto Sans CJK JP Bold"
SIDE = 480                      # 読む前に、この大きさに収める
SW, SH, LABEL_SIZES = 1200, 400, (28, 22, 18, 14)


def read_pixels(image):
    """見えている状態のコピーを縮めて、RGBA の並びを返す。元の画像は変えない。"""
    dup = gimp_io.visible_copy(image, "png")
    try:
        w, h = dup.get_width(), dup.get_height()
        k = min(1.0, SIDE / max(w, h))
        gimp_io.scale_to(dup, max(1, round(w * k)), max(1, round(h * k)))
        layer = dup.get_layers()[0]
        lw, lh = layer.get_width(), layer.get_height()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, lw, lh), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        dup.delete()


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise P.PaletteError(f"書体「{name}」が見つかりません")
    return font


def swatch(colors, font):
    """色見本（1200×400）。色ごとに同じ幅の帯を並べ、下に #RRGGBB と割合を書く。"""
    img = Gimp.Image.new(SW, SH, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    bw = SW // len(colors)
    for i, (c, s) in enumerate(colors):
        x = i * bw
        w = SW - x if i == len(colors) - 1 else bw
        gimp_io.add_rect_layer(img, None, P.hex_of(c), x, 0, w, SH, P.hex_of(c))
        label = [P.hex_of(c), f"{s * 100:.0f}%"]
        size = next((z for z in LABEL_SIZES
                     if all(Gimp.text_get_extents_font(t, float(z), font)[1] <= w - 12 for t in label)), None)
        if size is None:
            img.delete()
            raise P.PaletteError("色の数が多すぎて、色見本に文字が入りません")
        for j, t in enumerate(label):
            lay = Gimp.TextLayer.new(img, t, font, float(size), Gimp.Unit.pixel())
            img.insert_layer(lay, None, 0)
            lay.set_color(Gegl.Color.new(P.text_color(c)))
            lay.set_offsets(x + 6, SH - 24 - (2 - j) * round(size * 1.4))
            if lay.get_width() > w - 6:                     # 本当の幅でも確かめる
                img.delete()
                raise P.PaletteError("色見本の文字が、帯からはみ出しました")
    img.flatten()
    return img


def make(image, count, how, name, font_name, out_dir, mode):
    if mode not in P.MODES:
        raise P.PaletteError("することの選び方がちがいます")
    count, how, name = P.check_count(count), P.check_order(how), P.check_name(name)
    font = get_font(font_name)
    px, skipped = P.pixels(read_pixels(image))
    if not px:
        raise P.PaletteError("色を数える画素がありません（全部が透明に近い）")
    colors = P.order(P.median_cut(px, count), how)
    out = [f"パレット「{name}」：{len(colors)} 色"] + P.describe(colors, skipped)
    if mode == "preview":
        return [], colors, out
    if out_dir is None:
        raise P.PaletteError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    png_name, gpl_name = P.file_names(count)
    gpl = P.gpl_text(name, [c for c, _ in colors])
    img = swatch(colors, font)
    written = []
    try:
        target = export.reserve_output(dst, png_name)
        try:
            gimp_io.export_image(img, target, "png")
        except Exception:
            export.release_output(target)
            raise
        written.append(target)
    finally:
        img.delete()
    target = export.reserve_output(dst, gpl_name)
    try:
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(gpl)
    except Exception:
        export.release_output(target)
        raise
    written.append(target)
    return written, colors, out + [f"→ {t.name}" for t in written]


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "配色パレット", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, colors, out = make(image, g("count"), g("order"), g("name"), g("font"),
                                    gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, [P.hex_of(c) for c, _ in colors]))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Palette(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("写真から配色パレット...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("開いている画像から代表の色を取り出し、色見本の画像と GIMP のパレットのファイルを作ります",
                                    "画像は変えません。最初は見るだけです。書き出すときは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("count", "色の数（いちばん多くて）", None, P.COUNTS[0], P.COUNTS[1], 6, rw)
        how = Gimp.Choice.new()
        for i, (k, label) in enumerate(P.ORDERS.items()):
            how.add(k, i, label, "")
        procedure.add_choice_argument("order", "並べ方", None, how, "share", rw)
        procedure.add_string_argument("name", "パレットの名前", None, "写真の配色", rw)
        procedure.add_string_argument("font", "色見本の書体", None, FONT, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(P.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 2, 0, rw)
        procedure.add_string_array_return_value("colors", "色（#RRGGBB）", None, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Palette.__gtype__, sys.argv)
