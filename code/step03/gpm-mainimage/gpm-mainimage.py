#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-49：商品のメイン画像を、モールの決まりの目安で測る（Amazon の白い背景・商品の大きさ・長辺）

すること
- 見えている状態の画像で、4 辺の端の画素が全部純白（255,255,255）か、純白でない部分を囲む四角が
  画像の何 % か、長辺が何 px かを測り、○ △ × の目安を返す
- 「印のレイヤーを足す」にすると、囲む四角（赤）と、決まりの大きさの見本の四角（青）を、グループ 1 つで足す

セキュリティと決まり
- 開いている画像は変えない。読むのは複製。足すのは「メイン画像の目安」のグループ 1 つだけ（T05）
- 決まりの値は引数で変えられる（既定は 2026-11-19 に確かめた値）。結果は目安で、「合格」とは書かない（T17）
- 文字・ロゴ・小道具・商品の数は測らない。目で確かめる
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, mainimage as M
from gpm_core.safety import check_image_size

PROC = "plug-in-gpm-mainimage"
PLUG_IN_BINARY = "gpm-mainimage"
FIELDS = ["mode", "min-long", "zoom-long", "max-long", "fill-pct"]
FMT = "R'G'B'A u8"


def read(image):
    """見えている状態を、端の画素（縮めない）と、全体（大きければ縮める）で読む。"""
    W, H = image.get_width(), image.get_height()
    check_image_size(W, H)
    tmp = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        layer = Gimp.Layer.new_from_visible(image, tmp, "見えている状態")
        tmp.insert_layer(layer, None, 0)
        if not layer.has_alpha():
            layer.add_alpha()
        buf = layer.get_buffer()
        get = lambda x, y, w, h: bytes(buf.get(Gegl.Rectangle.new(x, y, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        edge = get(0, 0, W, 1) + get(0, H - 1, W, 1) + get(0, 1, 1, H - 2) + get(W - 1, 1, 1, H - 2)
        s = M.analysis_scale(W, H)
        if s > 1:
            Gimp.context_push()
            try:
                Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)   # 色を混ぜずに縮める（純白を残す）
                tmp.scale(W // s, H // s)
            finally:
                Gimp.context_pop()
            buf = tmp.get_layers()[0].get_buffer()
        w, h = W // s, H // s
        whole = bytes(buf.get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        return edge, whole, w, h, s
    finally:
        tmp.delete()


def outline(image, layer, x, y, w, h, t, color):
    image.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    image.select_rectangle(Gimp.ChannelOps.SUBTRACT, x + t, y + t, w - 2 * t, h - 2 * t)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()


def mark(image, box, s, rules):
    W, H = image.get_width(), image.get_height()
    saved = Gimp.Selection.save(image)
    group = Gimp.GroupLayer.new(image, "メイン画像の目安")
    image.insert_layer(group, None, 0)
    t = max(2, min(W, H) // 250)
    guide = Gimp.Layer.new(image, f"見本 {rules.fill_pct}%（青）", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0,
                           Gimp.LayerMode.NORMAL)
    image.insert_layer(guide, group, 0)
    gw, gh = W * rules.fill_pct // 100, H * rules.fill_pct // 100
    outline(image, guide, (W - gw) // 2, (H - gh) // 2, gw, gh, t, "#1565c0")
    if box is not None:
        x0, y0, x1, y1 = (v * s for v in box)
        red = Gimp.Layer.new(image, "囲む四角（赤）", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        image.insert_layer(red, group, 0)
        outline(image, red, x0, y0, min(x1, W) - x0, min(y1, H) - y0, t, "#d0021b")
    image.select_item(Gimp.ChannelOps.REPLACE, saved)
    image.remove_channel(saved)
    return group


def check(image, mode, rules):
    if mode not in M.MODES:
        raise M.MainImageError("することの選び方がちがいます")
    edge, whole, w, h, s = read(image)
    e = M.edge_stats(edge, rules.near)
    box, clear = M.white_box(whole, w, h)
    f = image.get_file()
    lines, bad = M.judge(image.get_width(), image.get_height(), s, e, box, clear, w * h, rules,
                         f.get_basename() if f is not None else None)
    if mode == "mark":
        image.undo_group_start()
        try:
            mark(image, box, s, rules)
        finally:
            image.undo_group_end()
        lines.insert(0, "「メイン画像の目安」のグループに、囲む四角（赤）と見本の四角（青）を足しました")
    return lines


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "メイン画像の目安", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        rules = M.make_rules(g("min-long"), g("zoom-long"), g("max-long"), g("fill-pct"))
        lines = check(image, g("mode"), rules)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class MainImage(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("商品のメイン画像の目安を測る...")
        procedure.add_menu_path("<Image>/Layer/GPM")              # 印のレイヤーを足すので「レイヤー」
        procedure.set_documentation("端の画素が純白か、商品を囲む四角の大きさ、長辺の画素数を測って、目安を出します",
                                    "既定は見るだけ。結果は目安で、文字やロゴは目で確かめます。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(M.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", GObject.ParamFlags.READWRITE)
        r = M.Rules()
        procedure.add_int_argument("min-long", "長辺のいちばん小さい値（px）", None, 1, 30000, r.min_long,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("zoom-long", "拡大の表示が効く長辺（px）", None, 1, 30000, r.zoom_long,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("max-long", "長辺のいちばん大きい値（px）", None, 1, 30000, r.max_long,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("fill-pct", "商品の大きさの目安（%）", None, 1, 100, r.fill_pct,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MainImage.__gtype__, sys.argv)
