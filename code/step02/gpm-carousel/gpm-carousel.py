#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-13：Instagram のカルーセル分割（つながる横長の画像を、同じ形のスライドに）

すること
- 開いている横長の画像（見えている状態）を、「スライドの幅 × 枚数」の帯に合わせ、等分に切る
- 切れ目に線を引いた「下見の画像」を作る（線は別のレイヤー。書き出す絵には入らない）
- 保存先のフォルダを選んだときだけ、スライドを JPEG で書き出す（「名前-01.jpg」から）

セキュリティと決まり
- 元の画像は変えない。新しい画像を作る（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前があれば、全部の名前に「-2」などをつけ、上書きしない（T04・T05）
- 途中で書き出しに失敗したら、この回に作ったファイルだけを消す（半分だけのセットを残さない）
- 書き出す画像には、撮影場所などのメタデータを入れない（T09）
- 切れ目が選択範囲（顔や文字）をまたぐとき・大きく切れるとき・広げるときは知らせる（T16）
- 大きさに上限（元の画像の縦横 12000px・帯は 1 億画素まで）（T03）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import carousel, export, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-carousel"
PLUG_IN_BINARY = "gpm-carousel"
LINE = "#FF1744"
LINE_W = 6


def make_strip(src_layer, p, bg):
    """帯（スライドの幅 × 枚数）の画像を作る。"""
    res = Gimp.Image.new(p.count * p.slide_w, p.slide_h, Gimp.ImageBaseType.RGB)
    try:
        res.undo_disable()
        base = Gimp.Layer.new(res, "背景", res.get_width(), res.get_height(), Gimp.ImageType.RGB_IMAGE, 100,
                              Gimp.LayerMode.NORMAL)
        res.insert_layer(base, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(bg))
            base.fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        photo = Gimp.Layer.new_from_drawable(src_layer, res)
        res.insert_layer(photo, None, 0)
        photo.scale(p.w, p.h, False)
        photo.set_offsets(p.x, p.y)
        layer = res.flatten()
        layer.set_name(f"帯（{carousel.describe(p)}）")
    except Exception:
        res.delete()
        raise
    return res


def add_guides(strip, p):
    """切れ目に線を引いたレイヤーを足す（書き出す絵には入れない）。"""
    g = Gimp.Layer.new(strip, "切れ目（書き出さない）", strip.get_width(), strip.get_height(),
                       Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    strip.insert_layer(g, None, 0)
    g.fill(Gimp.FillType.TRANSPARENT)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(LINE))
        for i in range(1, p.count):
            strip.select_rectangle(Gimp.ChannelOps.REPLACE, i * p.slide_w - LINE_W // 2, 0, LINE_W, p.slide_h)
            g.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(strip)
    finally:
        Gimp.context_pop()
    strip.undo_enable()


def build(image, ratio, count, fit, bg):
    count = carousel.check_count(int(count))
    bg = carousel.check_color(bg)
    dup = gimp_io.visible_copy(image, "jpeg")      # 見えている状態の、メタデータなしのコピー（透明は白）
    try:
        p = carousel.make_plan(dup.get_width(), dup.get_height(), ratio, count, fit)
        strip = make_strip(dup.get_layers()[0], p, bg)
    finally:
        dup.delete()
    ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    hits = carousel.seam_hits(p, (x1, y1, x2 - x1, y2 - y1) if non_empty else None)
    return strip, p, hits


def save(strip, p, out_dir, stem):
    out = Path(out_dir)
    if out.is_symlink() or not out.is_dir():
        raise ValueError("保存先のフォルダが見つかりません（リンクは使えません）")
    names = carousel.slide_names(stem, p.count, (e.name for e in out.iterdir()))
    made = []
    try:
        for i, name in enumerate(names):
            path = export.reserve_output(out, name)
            made.append(path)
            if path.name != name:
                raise FileExistsError(f"同じ名前のファイルが、途中でできました: {name}")
            one = strip.duplicate()
            try:
                one.crop(p.slide_w, p.slide_h, i * p.slide_w, 0)
                gimp_io.strip_metadata(one)
                gimp_io.export_image(one, path, "jpeg", 92)
            finally:
                one.delete()
            gimp_io.progress(i + 1, p.count, f"書き出し {i + 1}/{p.count}")
    except Exception:
        for path in made:                          # この回に作ったファイルだけを消す
            try:
                path.unlink()
            except OSError:
                pass
        raise
    return made


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "Instagram のカルーセル分割",
                                   ["ratio", "count", "fit", "background", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        strip, p, hits = build(image, config.get_property("ratio"), config.get_property("count"),
                               config.get_property("fit"), config.get_property("background"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    saved = []
    out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
    if out_dir is not None:
        src = gimp_io.source_path(image)
        try:
            saved = save(strip, p, out_dir, src.stem if src else "carousel")
        except Exception as e:
            strip.delete()
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                               GLib.Error(gimp_io.short_error(e)))
    add_guides(strip, p)
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(strip)
    found = carousel.notes(p, hits)
    lines = [f"カルーセル：{carousel.describe(p)}。元の画像は変えていません"] + found
    if saved:
        lines.append("書き出し（メタデータなし）：" + "、".join(x.name for x in saved))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, strip))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, p.count))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, [x.name for x in saved]))
    return rv


class Carousel(Gimp.PlugIn):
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
        procedure.set_image_types("*")
        procedure.set_menu_label("Instagram のカルーセル分割（横長を同じ形のスライドに）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("横長の画像を、スワイプしてつながるスライドに等分します",
                                    "顔や文字を選択範囲で囲んでおくと、切れ目がまたぐときに知らせます。"
                                    "元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        ratio = Gimp.Choice.new()
        for i, key in enumerate(carousel.RATIOS):
            ratio.add(key, i, carousel.RATIOS[key][2], "")
        procedure.add_choice_argument("ratio", "スライドの形", None, ratio, "4x5", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("count", "枚数（0 は自動）", None, 0, carousel.MAX_SLIDES, 0,
                                   GObject.ParamFlags.READWRITE)
        fit = Gimp.Choice.new()
        for i, key in enumerate(carousel.FITS):
            fit.add(key, i, carousel.FIT_NAMES[key], "")
        procedure.add_choice_argument("fit", "合わせ方", None, fit, "crop", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "余白の色（#RRGGBB）", None, "#FFFFFF", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ（選ばなければ書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "切れ目に線を引いた下見の画像", None, False,
                                         GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "スライドの枚数", None, 0, carousel.MAX_SLIDES, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("notes", "知らせ", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Carousel.__gtype__, sys.argv)
