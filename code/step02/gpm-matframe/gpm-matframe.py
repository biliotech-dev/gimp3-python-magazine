#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-15：額装プレビュー（マットと額をつけた見本の画像）

すること
- 開いている写真（見えている状態）を、マット（台紙）と額に入れた見本の画像を、新しく作る
- 写真を何 mm で印刷すればよいか（窓より、重ねる幅だけ大きく）と、そのときの解像度を知らせる
- 保存先のフォルダを選んだときだけ、見本を PNG で書き出す（「名前-frame.png」）

セキュリティと決まり
- 元の画像は変えない。新しい画像を作る（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前があれば「(2)」をつけ、上書きしない（T04・T05）
- 書き出す画像には、撮影場所などのメタデータを入れない（T09）
- 色は見本。画面と、実物のマットや額の色は違う（記事で説明）
- 大きさに上限（元の画像の縦横 12000px）（T03）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import export, gimp_io, matframe

PLUG_IN_PROC = "plug-in-gpm-matframe"
PLUG_IN_BINARY = "gpm-matframe"
BEVEL_MM = 1.0                  # 窓の切り口（白い線）の幅。見本のための値
BEVEL = "#FFFFFF"
EDGE = "#000000"                # 額の内側のふちの線（少し暗くする）


def rect_layer(img, name, box, color, opacity=100.0, hole=None):
    """box（左, 上, 右, 下）を color で塗ったレイヤー。hole があれば、そこは透明にする。"""
    W, H = img.get_width(), img.get_height()
    layer = Gimp.Layer.new(img, name, W, H, Gimp.ImageType.RGBA_IMAGE, opacity, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        img.select_rectangle(Gimp.ChannelOps.REPLACE, box[0], box[1], box[2] - box[0], box[3] - box[1])
        if hole:
            img.select_rectangle(Gimp.ChannelOps.SUBTRACT, hole[0], hole[1], hole[2] - hole[0], hole[3] - hole[1])
        layer.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
    finally:
        Gimp.context_pop()
    return layer


def build(image, p, long_px, mat_color, frame_color):
    e = matframe.edges_px(p, long_px)
    W, H = e["size"]
    dup = gimp_io.visible_copy(image, "jpeg")      # 見えている状態の、メタデータなしのコピー（透明は白）
    res = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        res.undo_disable()
        base = Gimp.Layer.new(res, "額", W, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
        res.insert_layer(base, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(frame_color))
            base.fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        x0, y0, x1, y1 = e["photo"]
        photo = Gimp.Layer.new_from_drawable(dup.get_layers()[0], res)
        res.insert_layer(photo, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
            photo.scale(x1 - x0, y1 - y0, False)
        finally:
            Gimp.context_pop()
        photo.set_offsets(x0, y0)
        photo.set_name("写真（ふちはマットの下）")
        mat, win = e["mat"], e["win"]
        rect_layer(res, "マット", mat, mat_color, hole=win)
        bev = max(1, round(BEVEL_MM * e["px_per_mm"]))
        rect_layer(res, "窓の切り口", (win[0] - bev, win[1] - bev, win[2] + bev, win[3] + bev), BEVEL, hole=win)
        rect_layer(res, "額の内側のふち", (mat[0] - 1, mat[1] - 1, mat[2] + 1, mat[3] + 1), EDGE, 40.0, hole=mat)
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    finally:
        dup.delete()
    return res, e


def save(res, out_dir, stem):
    out = Path(out_dir)
    if out.is_symlink() or not out.is_dir():
        raise ValueError("保存先のフォルダが見つかりません（リンクは使えません）")
    path = export.reserve_output(out, matframe.out_name(stem))
    one = res.duplicate()
    try:
        one.flatten()
        gimp_io.strip_metadata(one)
        gimp_io.export_image(one, path, "png")
    except Exception:
        export.release_output(path)
        raise
    finally:
        one.delete()
    return path


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "額装プレビュー",
                                   ["frame", "frame-width", "frame-height", "orientation", "mat", "bottom",
                                    "overlap", "border", "mat-color", "frame-color", "preview", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        g = config.get_property
        src_w, src_h = image.get_width(), image.get_height()
        p = matframe.make_plan(src_w, src_h, g("frame"), g("orientation"), g("mat"), g("overlap"), g("border"),
                               g("bottom"), g("frame-width"), g("frame-height"))
        mat_color = matframe.check_color(g("mat-color"), "マットの色")
        frame_color = matframe.check_color(g("frame-color"), "額の色")
        res, e = build(image, p, int(g("preview")), mat_color, frame_color)
    except Exception as ex:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(ex)))
    saved = []
    out_dir = gimp_io.gfile_to_path(g("output-folder"))
    if out_dir is not None:
        src = gimp_io.source_path(image)
        try:
            saved.append(save(res, out_dir, src.stem if src else None).name)
        except Exception as ex:
            res.delete()
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                               GLib.Error(gimp_io.short_error(ex)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(res)
    found = matframe.notes(p, src_w, src_h)
    lines = [f"額装プレビュー：{matframe.describe(p)}。元の画像は変えていません", matframe.print_note(p)] + found
    if saved:
        lines.append("書き出し（メタデータなし）：" + "、".join(saved))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, res))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, saved))
    return rv


class MatFrame(Gimp.PlugIn):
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
        procedure.set_menu_label("額装プレビュー（マット・額付き）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("写真を、マットと額に入れた見本の画像を作ります",
                                    "写真を何 mm で印刷すればよいかも知らせます。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        frame = Gimp.Choice.new()
        for i, key in enumerate(matframe.FRAMES):
            frame.add(key, i, matframe.FRAMES[key][2], "")
        procedure.add_choice_argument("frame", "額の大きさ（マットの外寸）", None, frame, "4giri",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("frame-width", "mm で入れるときの横（mm）", None, 0.0, 1200.0, 0.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("frame-height", "mm で入れるときの縦（mm）", None, 0.0, 1200.0, 0.0,
                                      GObject.ParamFlags.READWRITE)
        orient = Gimp.Choice.new()
        for i, key in enumerate(matframe.ORIENTS):
            orient.add(key, i, matframe.ORIENT_NAMES[key], "")
        procedure.add_choice_argument("orientation", "額の向き", None, orient, "auto", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("mat", "マットの幅（いちばん狭いところ。mm）", None, 5.0, 200.0, 40.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("bottom", "下のマットを広く（上の 1.2 倍）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("overlap", "写真に重ねる幅（mm）", None, 0.0, 10.0, 3.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("border", "額のふちの幅（mm）", None, 3.0, 80.0, 20.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("mat-color", "マットの色（#RRGGBB）", None, "#F5F3EE", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("frame-color", "額の色（#RRGGBB）", None, "#2B2B2B", GObject.ParamFlags.READWRITE)
        preview = Gimp.Choice.new()
        for i, v in enumerate(matframe.PREVIEWS):
            preview.add(str(v), i, f"長い辺 {v}px", "")
        procedure.add_choice_argument("preview", "見本の大きさ", None, preview, "1600", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ（選ばなければ書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "額装の見本の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("notes", "知らせ", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MatFrame.__gtype__, sys.argv)
