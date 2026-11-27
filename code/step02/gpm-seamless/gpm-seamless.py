#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-8：シームレスかどうかを、3×3 に並べて確かめる

すること
- 見えている状態の画像を、新しい画像に 3×3 で並べる（元の画像は変えない）
- 並べたときにとなり合う端（右端と左端、下端と上端）の差を数えて、目安の判定を出す
- 差が大きいところに、赤い印のレイヤーをつける。タイルの境目の線のレイヤー（最初は隠してある）もつける

セキュリティと決まり
- 元の画像は変えない。複製（visible_copy）で数え、新しい画像を作る（T05）
- 大きさは縦横 2000px まで（3×3 で 6000px まで）。開く前・作る前に確かめる（T03）
- 判定は目安。「目立ちにくい」でも、見てわかる継ぎ目が残ることはある（T17）
- ネットにつながない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import gimp_io, seamless

PLUG_IN_PROC = "plug-in-gpm-seamless"
PLUG_IN_BINARY = "gpm-seamless"
FMT = "R'G'B'A u8"
MARK = bytes([255, 0, 0, 255])
LINE = bytes([0, 160, 255, 255])


def get(layer, x, y, w, h):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def measure(layer, threshold):
    """(左右の継ぎ目, 上下の継ぎ目, ふだんの横の差, ふだんの縦の差) を返す。"""
    W, H = layer.get_width(), layer.get_height()
    lr = seamless.seam(get(layer, W - 1, 0, 1, H), get(layer, 0, 0, 1, H), threshold)
    tb = seamless.seam(get(layer, 0, H - 1, W, 1), get(layer, 0, 0, W, 1), threshold)
    inner_x = seamless.inner_mean(lambda i: get(layer, i, 0, 1, H), W)
    inner_y = seamless.inner_mean(lambda i: get(layer, 0, i, W, 1), H)
    return lr, tb, inner_x, inner_y


def new_layer(img, name, w, h):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    return layer


def make_preview(image, threshold):
    threshold = seamless.check_threshold(threshold)
    dup = gimp_io.visible_copy(image, "png")
    try:
        src = dup.get_layers()[0]
        W, H = src.get_width(), src.get_height()
        seamless.check_tile_size(W, H)
        lr, tb, ix, iy = measure(src, threshold)
        tile = get(src, 0, 0, W, H)
    finally:
        dup.delete()
    res = Gimp.Image.new(3 * W, 3 * H, Gimp.ImageBaseType.RGB)
    try:
        res.undo_disable()
        base = new_layer(res, "3×3（元の画像）", 3 * W, 3 * H)
        buf = base.get_buffer()
        for r in range(3):
            for c in range(3):
                buf.set(Gegl.Rectangle.new(c * W, r * H, W, H), FMT, tile)
        buf.flush()
        lines = new_layer(res, "タイルの境目の線", 3 * W, 3 * H)
        lb = lines.get_buffer()
        for k in (1, 2):
            lb.set(Gegl.Rectangle.new(k * W, 0, 1, 3 * H), FMT, LINE * (3 * H))
            lb.set(Gegl.Rectangle.new(0, k * H, 3 * W, 1), FMT, LINE * (3 * W))
        lb.flush()
        lines.set_visible(False)                     # 線は継ぎ目を隠すので、最初は見せない
        marks = new_layer(res, f"差が大きい継ぎ目（差 {threshold} より大きい）", 3 * W, 3 * H)
        mb = marks.get_buffer()
        for start, n in seamless.runs(lr.marks):     # 左右の継ぎ目：縦の境目の両側 2px
            for k in (1, 2):
                for r in range(3):
                    mb.set(Gegl.Rectangle.new(k * W - 2, r * H + start, 4, n), FMT, MARK * (4 * n))
        for start, n in seamless.runs(tb.marks):     # 上下の継ぎ目：横の境目の両側 2px
            for k in (1, 2):
                for c in range(3):
                    mb.set(Gegl.Rectangle.new(c * W + start, k * H - 2, n, 4), FMT, MARK * (4 * n))
        mb.flush()
        for l in (base, lines, marks):
            l.update(0, 0, 3 * W, 3 * H)
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    return res, lr, tb, ix, iy


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "シームレスの確認", ["threshold"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        res, lr, tb, ix, iy = make_preview(image, config.get_property("threshold"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(res)
    Gimp.message(seamless.describe("左右の継ぎ目", lr, ix) + "\n" + seamless.describe("上下の継ぎ目", tb, iy) +
                 "\n判定は目安です。3×3 の画像を、拡大と縮小の両方で見て確かめてください")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, res))
    rv.insert(2, GObject.Value(GObject.TYPE_DOUBLE, lr.mean))
    rv.insert(3, GObject.Value(GObject.TYPE_DOUBLE, tb.mean))
    return rv


class Seamless(Gimp.PlugIn):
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
        procedure.set_menu_label("シームレスの確認（3×3）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("画像を 3×3 に並べた新しい画像を作り、継ぎ目の差を数えます",
                                    "元の画像は変えません。判定は目安です。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        lo, hi, default = seamless.THRESHOLD
        procedure.add_int_argument("threshold", f"印をつける差（{lo}〜{hi}）", None, lo, hi, default,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "3×3 の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_double_return_value("lr-mean", "左右の継ぎ目の差の平均", None, 0.0, 255.0, 0.0,
                                          GObject.ParamFlags.READWRITE)
        procedure.add_double_return_value("tb-mean", "上下の継ぎ目の差の平均", None, 0.0, 255.0, 0.0,
                                          GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Seamless.__gtype__, sys.argv)
