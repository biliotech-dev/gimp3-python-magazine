#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-11：フリマ出品画像セット（正方形・明るさ・傷のアップ枠）

すること
- 開いている商品写真（見えている状態）から、新しい画像を作る
  1 枚め：正方形（720・1080・1200px）。余白を足す（最初の値）／真ん中を切る。明るさ -50〜50
  2 枚め：選択範囲で囲んだ傷を、丸い窓に拡大して反対側の角に置き、元の場所にも丸い印をつけたもの
- 保存先のフォルダを選んだときだけ、JPEG で書き出す（「名前-1-main.jpg」「名前-2-closeup.jpg」）

セキュリティと決まり
- 元の画像は変えない。新しい画像を作る（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前があれば「(2)」をつけ、上書きしない（T04・T05）
- 書き出す画像には、撮影場所などのメタデータを入れない（T09）
- 明るさを上げて白く飛んだ画素が増えたら知らせる。加工で実物と違って見えないように（T17）
- 大きさに上限（写真の縦横 8000px まで）（T03）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import adjust, export, flea, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-flea"
PLUG_IN_BINARY = "gpm-flea"


def rgb_of(layer, x, y, w, h) -> bytes:
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def brighten(layer, strength):
    if strength == 0:
        return
    op, params = adjust.preset_params("brightness", strength)
    f = Gimp.DrawableFilter.new(layer, op, "明るさ")
    cfg = f.get_config()
    for key, value in params:
        cfg.set_property(key, value)
    layer.merge_filter(f)


def visible_part(sq):
    """正方形の中に見えている、縮めた写真の範囲（写真のレイヤーの中の x, y, w, h）。"""
    x0, y0 = max(0, -sq.x), max(0, -sq.y)
    return x0, y0, min(sq.w, sq.size - sq.x) - x0, min(sq.h, sq.size - sq.y) - y0


def make_main(src_layer, sq, fit, strength, bg):
    res = Gimp.Image.new(sq.size, sq.size, Gimp.ImageBaseType.RGB)
    try:
        res.undo_disable()
        base = Gimp.Layer.new(res, "背景", sq.size, sq.size, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
        res.insert_layer(base, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(bg))
            base.fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        photo = Gimp.Layer.new_from_drawable(src_layer, res)
        res.insert_layer(photo, None, 0)
        photo.scale(sq.w, sq.h, False)
        photo.set_offsets(sq.x, sq.y)
        vx, vy, vw, vh = visible_part(sq)
        before = flea.white_ratio(rgb_of(photo, vx, vy, vw, vh))
        brighten(photo, strength)
        after = flea.white_ratio(rgb_of(photo, vx, vy, vw, vh))
        layer = res.flatten()
        layer.set_name(f"出品用（{flea.describe(sq, fit)}）")
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    return res, before, after


def ring(img, layer, x, y, d, t, color):
    """(x, y) を左上とする直径 d の円の、太さ t の輪を塗る。"""
    img.select_ellipse(Gimp.ChannelOps.REPLACE, x, y, d, d)
    img.select_ellipse(Gimp.ChannelOps.SUBTRACT, x + t, y + t, d - 2 * t, d - 2 * t)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)


def make_closeup(main, dup, sq, sel, strength):
    c = flea.plan_closeup(sq, sel)
    k = sq.scale * c.zoom                          # 元の 1px → 窓の中の px
    sx, sy = sel[0] + sel[2] / 2, sel[1] + sel[3] / 2
    half = c.d / 2 / k + 2
    rx, ry = max(0, int(sx - half)), max(0, int(sy - half))
    rw = min(dup.get_width(), int(sx + half) + 1) - rx
    rh = min(dup.get_height(), int(sy + half) + 1) - ry
    part = dup.duplicate()
    res = main.duplicate()
    try:
        part.crop(rw, rh, rx, ry)
        res.undo_disable()
        z = Gimp.Layer.new_from_drawable(part.get_layers()[0], res)
        z.set_name(f"アップ（{c.zoom * sq.scale:.1f} 倍）")
        res.insert_layer(z, None, 0)
        z.scale(max(1, round(rw * k)), max(1, round(rh * k)), False)
        z.set_offsets(round(c.ix + c.d / 2 - (sx - rx) * k), round(c.iy + c.d / 2 - (sy - ry) * k))
        brighten(z, strength)
        Gimp.context_push()
        try:
            Gimp.context_set_antialias(True)
            res.select_ellipse(Gimp.ChannelOps.REPLACE, c.ix, c.iy, c.d, c.d)
            z.add_mask(z.create_mask(Gimp.AddMaskType.SELECTION))
            marks = Gimp.Layer.new(res, "丸い枠と印", sq.size, sq.size, Gimp.ImageType.RGBA_IMAGE, 100,
                                   Gimp.LayerMode.NORMAL)
            res.insert_layer(marks, None, 0)
            marks.fill(Gimp.FillType.TRANSPARENT)
            ring(res, marks, c.ix, c.iy, c.d, c.ring * 2, "#FFFFFF")
            ring(res, marks, c.ix, c.iy, c.d, c.ring, flea.RING)
            r = c.mark_r
            ring(res, marks, round(c.cx - r), round(c.cy - r), 2 * r, c.ring, flea.RING)
            Gimp.Selection.none(res)
        finally:
            Gimp.context_pop()
        layer = res.flatten()
        layer.set_name("傷のアップ")
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    finally:
        part.delete()
    return res, c


def build(image, size, fit, strength, bg, closeup):
    size = flea.check_size(int(size))
    strength = flea.check_brightness(strength)
    bg = flea.check_color(bg)
    dup = gimp_io.visible_copy(image, "png")       # 見えている状態の、メタデータなしのコピー
    try:
        sq = flea.plan_square(dup.get_width(), dup.get_height(), size, fit)
        main, before, after = make_main(dup.get_layers()[0], sq, fit, strength, bg)
        up = info = None
        ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
        if closeup and non_empty:
            try:
                up, info = make_closeup(main, dup, sq, (x1, y1, x2 - x1, y2 - y1), strength)
            except Exception:
                main.delete()
                raise
    finally:
        dup.delete()
    return main, up, sq, before, after, info


def save(images, out_dir, stem):
    out = Path(out_dir)
    if out.is_symlink() or not out.is_dir():
        raise ValueError("保存先のフォルダが見つかりません（リンクは使えません）")
    stem = safety.safe_filename(stem, default="item")[:60]
    saved = []
    for img, tail in images:
        path = export.reserve_output(out, f"{stem}-{tail}.jpg")
        try:
            gimp_io.strip_metadata(img)
            gimp_io.export_image(img, path, "jpeg", 90)
        except Exception:
            export.release_output(path)
            raise
        saved.append(path)
    return saved


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フリマ出品画像セット",
                                   ["size", "fit", "brightness", "background", "closeup", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    fit = config.get_property("fit")
    try:
        main, up, sq, before, after, info = build(image, config.get_property("size"), fit,
                                                  config.get_property("brightness"),
                                                  config.get_property("background"), config.get_property("closeup"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    saved = []
    out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
    if out_dir is not None:
        src = gimp_io.source_path(image)
        try:
            saved = save([(main, "1-main")] + ([(up, "2-closeup")] if up else []), out_dir,
                         src.stem if src else "item")
        except Exception as e:
            for im in (main, up):
                if im:
                    im.delete()
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                               GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        for im in (main, up):
            if im:
                Gimp.Display.new(im)
    lines = [f"フリマ出品画像：{flea.describe(sq, fit)}。元の画像は変えていません"]
    lines.append(f"白く飛んだところ（毎回見せる）：{before:.1f}% → {after:.1f}%（{after - before:+.1f} ポイント）")
    note = flea.clip_note(before, after)
    if note:
        lines.append(note)
    if info:
        lines.append(f"傷のアップ：元の写真の {info.zoom * sq.scale:.1f} 倍")
    if saved:
        lines.append("書き出し（メタデータなし）：" + "、".join(p.name for p in saved))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, main))
    rv.insert(2, GObject.Value(Gimp.Image, up))
    rv.insert(3, GObject.Value(GObject.TYPE_DOUBLE, before))
    rv.insert(4, GObject.Value(GObject.TYPE_DOUBLE, after))
    rv.insert(5, GObject.Value(GObject.TYPE_STRV, [p.name for p in saved]))
    return rv


class Flea(Gimp.PlugIn):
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
        procedure.set_menu_label("フリマ出品画像セット（正方形・明るさ・傷のアップ）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("商品写真から、正方形の出品画像と、傷を丸い窓で拡大した画像を作ります",
                                    "傷のアップは、先に傷のまわりを選択範囲で囲んでおきます。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        size = Gimp.Choice.new()
        for i, key in enumerate(flea.SIZES):
            size.add(str(key), i, flea.SIZE_NAMES[key], "")
        procedure.add_choice_argument("size", "大きさ", None, size, "1080", GObject.ParamFlags.READWRITE)
        fit = Gimp.Choice.new()
        for i, key in enumerate(flea.FITS):
            fit.add(key, i, flea.FIT_NAMES[key], "")
        procedure.add_choice_argument("fit", "正方形のしかた", None, fit, "pad", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("brightness", "明るさ（-50〜50）", None, -50, 50, 0, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "余白の色（#RRGGBB）", None, "#FFFFFF", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("closeup", "選択範囲の傷をアップにする", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ（選ばなければ書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("main", "正方形の出品画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("closeup", "傷のアップ（選択範囲がなければなし）", None, True,
                                         GObject.ParamFlags.READWRITE)
        procedure.add_double_return_value("white-before", "白く飛んだ画素の割合（明るさを変える前、%）", None,
                                          0.0, 100.0, 0.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_return_value("white-after", "白く飛んだ画素の割合（変えたあと、%）", None,
                                          0.0, 100.0, 0.0, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Flea.__gtype__, sys.argv)
