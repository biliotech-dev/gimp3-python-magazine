#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-45：フキダシと縦書きのセリフ（CLIP STUDIO PAINT のフキダシと縦書きのテキストの代わり）

すること
- セリフを縦書き（右から左の列）の文字レイヤーにする。英数字は立てる（選べば横に寝かせる）
- 文字の四角が中に入る大きさの楕円（か角の丸い四角）のフキダシを、白の地と黒の線で描き、しっぽをつける
- フキダシと文字を 1 つのグループにまとめて、いちばん上に足す。作業中の選択範囲は、終わったら元にもどす

決まり
- AI ではない。ネット・外部コマンドは使わない。ファイルは書かない。今あるレイヤーは変えない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import balloon, gimp_io, safety, text

PROC = "plug-in-gpm-balloon"
PLUG_IN_BINARY = "gpm-balloon"
FIELDS = ["words", "size", "font", "letters", "shape", "tail", "center-x", "center-y", "line"]
DIRS = {"upright": Gimp.TextDirection.TTB_RTL_UPRIGHT, "sideways": Gimp.TextDirection.TTB_RTL}


def paint(img, layer, b, pts, shape, size, t):
    """フキダシの形を選び、黒で塗ってから、線の太さだけ内側を白で塗る（線はフキダシの内側に入る）。"""
    if shape == "ellipse":
        img.select_ellipse(Gimp.ChannelOps.REPLACE, b.x, b.y, b.w, b.h)
    else:
        r = min(size * 0.8, b.w / 2, b.h / 2)
        img.select_round_rectangle(Gimp.ChannelOps.REPLACE, b.x, b.y, b.w, b.h, r, r)
    if pts:
        img.select_polygon(Gimp.ChannelOps.ADD, pts)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new("#000000"))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.shrink(img, t)
        Gimp.context_set_foreground(Gegl.Color.new("#ffffff"))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フキダシと縦書きのセリフ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    image.undo_group_start()
    saved, group = None, None
    try:
        rows = balloon.lines_of(g("words"))
        size = balloon.check_size(g("size"))
        line = balloon.line_px(size, g("line"))
        fname = text.check_font_name("書体", g("font"))
        font = Gimp.Font.get_by_name(fname)
        if font is None:
            raise ValueError(f"書体「{safety.clean_text(fname)[:40]}」が見つかりません。日本語の書体の名前（例：Noto Sans CJK JP Regular）を書いてください")
        W, H = image.get_width(), image.get_height()
        cx = W / 2 if g("center-x") < 0 else g("center-x")
        cy = H / 2 if g("center-y") < 0 else g("center-y")
        if not Gimp.Selection.is_empty(image):
            saved = Gimp.Selection.save(image)          # 作業中の選択範囲を、終わったら元にもどす
        group = Gimp.GroupLayer.new(image, balloon.layer_name(rows))
        image.insert_layer(group, None, 0)
        t = Gimp.TextLayer.new(image, "\n".join(rows), font, size, Gimp.Unit.pixel())
        image.insert_layer(t, group, 0)
        t.set_name("セリフ")
        t.set_color(Gegl.Color.new("#000000"))
        t.set_base_direction(DIRS[g("letters")])        # 縦書きにすると、レイヤーの右の端を基準に左へ広がる（失敗 2）
        tw, th = t.get_width(), t.get_height()
        t.set_offsets(round(cx - tw / 2), round(cy - th / 2))   # 向きを決めたあとで置く
        b = balloon.balloon_box(cx, cy, tw, th, size, g("shape"))
        pts = balloon.tail_points(b, g("tail"), size)
        o = balloon.outer(b, pts)
        bl = Gimp.Layer.new(image, "フキダシ", o.w, o.h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
        image.insert_layer(bl, group, 1)                # 文字の下
        bl.set_offsets(o.x, o.y)
        bl.fill(Gimp.FillType.TRANSPARENT)
        paint(image, bl, b, pts, g("shape"), size, line)
        lines = [f"「{group.get_name()}」を足しました（縦書き・{len(rows)} 行・文字 {size}px・"
                 f"{balloon.SHAPES[g('shape')]} {b.w}×{b.h}px・線 {line}px・しっぽ {balloon.TAILS[g('tail')]}）",
                 f"1 行目「{safety.clean_text(rows[0])[:20]}」は、いちばん右の列です（右から左へ読みます）"]
        if g("letters") == "sideways" and any(c.isascii() and c.isalnum() for c in "".join(rows)):
            lines.append("注意：英数字は横に寝ています。立てるときは「英数字」を「立てる」にしてください")
        if balloon.off_image(o, W, H):
            lines.append(f"注意：フキダシが画像の外にはみ出しています（{o.x},{o.y} から {o.w}×{o.h}px）。真ん中の位置か文字の大きさを変えてください")
    except Exception as e:
        if group is not None and group.is_valid():
            image.remove_layer(group)
        _restore(image, saved)
        image.undo_group_end()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    _restore(image, saved)
    image.set_selected_layers([group])
    image.undo_group_end()
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def _restore(image, saved):
    if saved is not None and saved.is_valid():
        image.select_item(Gimp.ChannelOps.REPLACE, saved)
        image.remove_channel(saved)
    else:
        Gimp.Selection.none(image)


class Balloon(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("フキダシと縦書きのセリフを足す...")
        procedure.add_menu_path("<Image>/Layer/GPM")        # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("縦書きのセリフと、それが入る大きさのフキダシを、グループにして足します",
                                    "今あるレイヤーは変えません。ファイルは書きません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("words", "セリフ（「／」で改行）", None, "こんにちは／元気？", GObject.ParamFlags.READWRITE)
        lo, hi, default = balloon.SIZE
        procedure.add_int_argument("size", "文字の大きさ（px）", None, lo, hi, default, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font", "書体の名前", None, "Noto Sans CJK JP Regular", GObject.ParamFlags.READWRITE)
        d = Gimp.Choice.new()
        d.add("upright", 0, "立てる", "")
        d.add("sideways", 1, "横に寝かせる", "")
        procedure.add_choice_argument("letters", "英数字", None, d, "upright", GObject.ParamFlags.READWRITE)
        sh = Gimp.Choice.new()
        for i, (k, v) in enumerate(balloon.SHAPES.items()):
            sh.add(k, i, v, "")
        procedure.add_choice_argument("shape", "フキダシの形", None, sh, "ellipse", GObject.ParamFlags.READWRITE)
        tl = Gimp.Choice.new()
        for i, (k, v) in enumerate(balloon.TAILS.items()):
            tl.add(k, i, v, "")
        procedure.add_choice_argument("tail", "しっぽの向き", None, tl, "down-left", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("center-x", "真ん中の x（-1 で画像の真ん中）", None, -1, 100000, -1, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("center-y", "真ん中の y（-1 で画像の真ん中）", None, -1, 100000, -1, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("line", "線の太さ（px。0 で文字の 1/16）", None, 0, 20, 0, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Balloon.__gtype__, sys.argv)
