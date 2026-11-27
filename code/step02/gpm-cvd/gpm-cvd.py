#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-20：色覚シミュレーションのレポートを書き出す

すること
- 見えている状態のコピーを縮めて、1型（P型）・2型（D型）・3型（T型）の見え方に近づけた絵を作る
- 元の絵と並べて、見出しをつけた 1 枚の PNG（「名前-cvd.png」）を書き出す
- 面積の多い色のうち、もとは違うのに、シミュレーションでは近く見える色の組を知らせる

GIMP の「表示」→「ディスプレイフィルター」の色覚の表示は、画面に出すだけで書き出せない。
そこで、同じ考え方の計算（Viénot 1999・Brettel 1997。sRGB を直線の明るさに戻してから）を、自分で行う。

セキュリティと決まり
- 元の画像は変えない。コピーで計算する（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前は「 (2)」。リンクのフォルダは断る（T04・T05）
- レポートには「目安」と書く。同じ型の人でも見え方は同じではない
- AI は使わない。ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import cvd, export, gimp_io

PLUG_IN_PROC = "plug-in-gpm-cvd"
PLUG_IN_BINARY = "gpm-cvd"
FMT = "R'G'B' u8"
FOOTER = "シミュレーション（目安）。同じ型の人でも、見え方は同じではありません"


def small_copy(image, panel):
    """見えている状態のコピー（透明は白）を、長い辺が panel 以下になるまで縮める。"""
    dup = gimp_io.visible_copy(image, "jpeg")
    try:
        w, h = cvd.fit(dup.get_width(), dup.get_height(), panel)
        if (w, h) != (dup.get_width(), dup.get_height()):
            dup.scale(w, h)
        layer = dup.get_layers()[0]
        data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.CLAMP))
    finally:
        dup.delete()
    return w, h, data


def put(img, name, data, x, y, w, h):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.set_offsets(x, y)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    layer.update(0, 0, w, h)


JP_FONTS = ("Noto Sans CJK JP Regular", "Noto Sans JP Regular", "Yu Gothic UI Regular", "Meiryo Regular",
            "Hiragino Sans W3")          # Linux で名前を確認したのは最初の 1 つだけ（ほかは要実機確認）


def jp_font():
    """日本語の見出し用。あるものを使い、なければ今のフォント（フォントは同梱しない）。"""
    for name in JP_FONTS:
        f = Gimp.Font.get_by_name(name)
        if f is not None:
            return f
    return Gimp.context_get_font()


def label(img, text, x, y, size=20.0):
    t = Gimp.TextLayer.new(img, text, jp_font(), size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#000000"))
    t.set_offsets(x, y)


def build(w, h, panels):
    """[(見出し, 画素)] を 2 列に並べた新しい画像。"""
    W, H, pos = cvd.layout(w, h, len(panels))
    H += cvd.LABEL_H
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        gimp_io.add_rect_layer(img, None, "背景", 0, 0, W, H, "#FFFFFF")
        for (title, data), (x, y) in zip(panels, pos):
            put(img, title, data, x, y, w, h)
            label(img, title, x, y - cvd.LABEL_H + 8)
        label(img, FOOTER, cvd.GAP, H - cvd.LABEL_H + 8, 16.0)
        img.undo_enable()
    except Exception:
        img.delete()
        raise
    return img


def make(image, kinds, severity, panel):
    cvd.check_severity(severity)
    cvd.check_panel(panel)
    w, h, data = small_copy(image, panel)
    panels = [("元の画像", data)]
    for i, k in enumerate(kinds):
        gimp_io.progress(i, len(kinds), f"色覚シミュレーション {cvd.KINDS[k]}")
        panels.append((cvd.KINDS[k], cvd.simulate_bytes(data, k, severity)))
    gimp_io.progress(1, 1, "色覚シミュレーション 完了")
    colors = [c for c, _share in cvd.palette(data)]
    found = [cvd.pair_line(k, p) for k in kinds for p in cvd.confusable(colors, k, severity)]
    return build(w, h, panels), (w, h), found


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "色覚シミュレーション",
                                   ["severity", "panel-size", "include-tritan", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    kinds = ["p", "d"] + (["t"] if g("include-tritan") else [])
    try:
        out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        report, size, found = make(image, kinds, g("severity"), g("panel-size"))
    except Exception as ex:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    src = gimp_io.source_path(image)
    path = None
    try:
        path = export.reserve_output(out_dir, f"{src.stem if src else 'image'}-cvd.png")
        flat = report.duplicate()
        try:
            flat.flatten()
            gimp_io.export_image(flat, path, "png")
        finally:
            flat.delete()
    except Exception as ex:
        if path is not None:
            export.release_output(path)
        report.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(report)
    lines = [cvd.describe(kinds, g("severity"), size)]
    lines += found or ["面積の多い色どうしで、とくに近く見える組は見つかりませんでした（細い線や小さな文字は、目で確かめてください）"]
    lines += [cvd.DISCLAIMER, "書き出し：" + path.name]
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, report))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, [path.name]))
    return rv


class Cvd(Gimp.PlugIn):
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
        procedure.set_menu_label("色覚シミュレーションのレポートを書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("1型・2型・3型の色覚の見え方に近づけた絵を、元の絵と並べて PNG に書き出します",
                                    "シミュレーションは目安です。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_double_argument("severity", "強さ（1.0 は 2色覚。小さくすると異常3色覚の目安）", None,
                                      cvd.MIN_SEVERITY, cvd.MAX_SEVERITY, 1.0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("panel-size", "1 枚の大きさ（長い辺の px）", None, cvd.MIN_PANEL, cvd.MAX_PANEL, 480,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("include-tritan", "3型（T型）も入れる", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    False, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("report", "レポートの画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("pairs", "近く見える色の組", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Cvd.__gtype__, sys.argv)
