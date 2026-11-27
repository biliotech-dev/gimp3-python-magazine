#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-2：2 枚の画像の違いを強調（修正前後の確認・左右に並べた比較）

すること
- 開いている画像（後）と、選んだもう 1 枚（前）の「見えている状態」を、画素ごとに比べる
- 差が「しきい値」より大きい画素に、赤などの印をつけた新しい画像を作る
- 小さな違いも見えるように、印を太らせる（px）。違うところ全体を四角で囲む
- 並べ方：後の画像に印／前と後を左右に並べて、後に印（ステップ1 の左右比較をここにまとめた）
- 違う画素の数・割合・範囲を知らせる

セキュリティと決まり
- 2 枚とも、開いている画像は変えない（見えている状態のコピーを読むだけ）
- 大きさが違う 2 枚は比べない。比べる画素は 1600 万まで（T03）
- しきい値・太らせる幅・色は、決まった範囲と形だけ
- 「違いなし」は、しきい値より大きい違いがない、という意味（T17）
- 両方とも完全に透明な画素は、同じとみなす（中に残った見えない色は比べない）
- ファイルを書かない。ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import diff, gimp_io, text as gtext

PLUG_IN_PROC = "plug-in-gpm-diff"
PLUG_IN_BINARY = "gpm-diff"
LAYOUTS = {"overlay": "後の画像に印をつける", "side": "前と後を左右に並べて、後に印をつける"}
DEFAULT_COLOR = "#FF0000"
MARGIN, GAP, LABEL_H = 24, 24, 28
FRAME_W = 2


def canvas_rgba(img):
    """見えている状態を、キャンバスの大きさの R'G'B'A（1 色 1 バイト）で読む。元の画像は変えない。"""
    w, h = img.get_width(), img.get_height()
    flat = gimp_io.visible_copy(img, "png")
    try:
        layer = flat.get_layers()[0]
        _, ox, oy = layer.get_offsets()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(-ox, -oy, w, h), 1.0, "R'G'B'A u8",
                                            Gegl.AbyssPolicy.NONE))
    finally:
        flat.delete()


def put_pixels(img, name, rgba, x, y, w, h):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.set_offsets(x, y)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", rgba)
    buf.flush()
    return layer


def add_marks(img, mask, x, y, w, h, grow, box, color):
    """印（mask）を選択範囲にして太らせ、色で塗る。違うところ全体を四角で囲む。"""
    marks = Gimp.Layer.new(img, "違い（印）", w, h, Gimp.ImageType.RGBA_IMAGE, 70, Gimp.LayerMode.NORMAL)
    img.insert_layer(marks, None, 0)
    marks.set_offsets(x, y)
    marks.fill(Gimp.FillType.TRANSPARENT)
    chan = Gimp.Channel.new(img, "gpm-違い（作業用）", img.get_width(), img.get_height(), 100,
                            Gegl.Color.new("black"))
    img.insert_channel(chan, None, 0)
    try:
        buf = chan.get_buffer()
        buf.set(Gegl.Rectangle.new(x, y, w, h), "Y u8", mask)
        buf.flush()
        img.select_item(Gimp.ChannelOps.REPLACE, chan)
        if grow:
            Gimp.Selection.grow(img, grow)
        marks.edit_fill(Gimp.FillType.FOREGROUND)
        bx, by, bw, bh = box
        pad = grow + FRAME_W
        frame = Gimp.Layer.new(img, "違いのあるところ（四角）", w, h, Gimp.ImageType.RGBA_IMAGE, 100,
                               Gimp.LayerMode.NORMAL)
        img.insert_layer(frame, None, 0)
        frame.set_offsets(x, y)
        frame.fill(Gimp.FillType.TRANSPARENT)
        x1, y1 = max(0, bx - pad), max(0, by - pad)
        x2, y2 = min(w, bx + bw + pad), min(h, by + bh + pad)
        img.select_rectangle(Gimp.ChannelOps.REPLACE, x + x1, y + y1, x2 - x1, y2 - y1)
        Gimp.context_set_line_width(FRAME_W)
        Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
        frame.edit_stroke_selection()
    finally:
        Gimp.Selection.none(img)
        img.remove_channel(chan)


def label(img, text_, x, y):
    t = Gimp.TextLayer.new(img, text_, Gimp.context_get_font(), 16.0, Gimp.Unit.pixel())   # フォントは同梱しない
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#000000"))
    t.set_offsets(x, y)
    return t


def compare_images(after_img, before_img, threshold, grow, layout, color):
    if before_img is None or not before_img.is_valid():
        raise ValueError("比べる前の画像を選んでください")
    if before_img.get_id() == after_img.get_id():
        raise ValueError("同じ画像どうしは比べられません。比べる前の画像を、別に開いてください")
    if layout not in LAYOUTS:
        raise ValueError("並べ方は、表にあるものだけです")
    diff.check_threshold(threshold)
    if not diff.GROW[0] <= grow <= diff.GROW[1]:
        raise ValueError(f"太らせる幅は {diff.GROW[0]}〜{diff.GROW[1]}px です")
    gtext.check_color(color)
    w, h = after_img.get_width(), after_img.get_height()
    diff.check_same_size((before_img.get_width(), before_img.get_height()), (w, h))
    diff.check_pixels(w, h)
    before, after = canvas_rgba(before_img), canvas_rgba(after_img)
    mask, count, biggest = diff.diff_mask(before, after, threshold)
    box = diff.bounding_box(mask, w)
    if layout == "overlay":
        sw, sh, ax, ay = w, h, 0, 0
    else:
        sw, sh = 2 * w + GAP + 2 * MARGIN, h + LABEL_H + 2 * MARGIN
        ax, ay = MARGIN + w + GAP, MARGIN + LABEL_H
    gimp_io.check_image_size(sw, sh)
    res = Gimp.Image.new(sw, sh, Gimp.ImageBaseType.RGB)
    try:
        res.undo_disable()
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            Gimp.context_set_antialias(True)
            if layout == "side":
                bg = Gimp.Layer.new(res, "下地", sw, sh, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
                res.insert_layer(bg, None, 0)
                bg.fill(Gimp.FillType.WHITE)
                put_pixels(res, "前（比べる前）", before, MARGIN, ay, w, h)
                label(res, "前", MARGIN, MARGIN)
                label(res, "後", ax, MARGIN)
            put_pixels(res, "後（今の画像）", after, ax, ay, w, h)
            if box is not None:
                add_marks(res, mask, ax, ay, w, h, grow, box, color)
        finally:
            Gimp.context_pop()
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    return res, count, w * h, biggest, box


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "差分の強調",
                                   ["before", "threshold", "grow", "layout", "color"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    t = config.get_property("threshold")
    try:
        res, count, total, biggest, box = compare_images(
            image, config.get_property("before"), t, config.get_property("grow"),
            config.get_property("layout"), config.get_property("color"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(res)
    if box is None:
        Gimp.message(f"しきい値 {t} より大きい違いは、見つかりませんでした（いちばん大きい差は {biggest}）。"
                     "しきい値以下の違いは数えていません")
    else:
        Gimp.message(f"違う画素：{count}（{diff.ratio_text(count, total)}）。範囲：左上 ({box[0]}, {box[1]})・"
                     f"{box[2]}x{box[3]}。しきい値 {t}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, res))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, count))
    return rv


class Diff(Gimp.PlugIn):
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
        procedure.set_menu_label("差分の強調...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("今の画像（後）と、選んだ画像（前）の違いに印をつけた、新しい画像を作ります",
                                    "2 枚とも変えません。大きさが同じ画像だけを比べます。"
                                    "しきい値以下の違いは数えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_image_argument("before", "比べる前の画像", None, True, GObject.ParamFlags.READWRITE)
        lo, hi, d = diff.THRESHOLD
        procedure.add_int_argument("threshold", "しきい値（0〜255。この差までは同じとみなす）", None, lo, hi, d,
                                   GObject.ParamFlags.READWRITE)
        lo, hi, d = diff.GROW
        procedure.add_int_argument("grow", "印を太らせる幅（px）", None, lo, hi, d, GObject.ParamFlags.READWRITE)
        lay = Gimp.Choice.new()
        for i, (lid, text_) in enumerate(LAYOUTS.items()):
            lay.add(lid, i, text_, "")
        procedure.add_choice_argument("layout", "並べ方", None, lay, "overlay", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "印の色（#RRGGBB）", None, DEFAULT_COLOR, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "印をつけた画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "違う画素の数", None, 0, GLib.MAXINT, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Diff.__gtype__, sys.argv)
