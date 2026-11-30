#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-32：数を数える（Photoshop のカウントツールと「選択範囲で数える」の代わり）

すること
- 見えている画像の暗いもの（か明るいもの）、または選択範囲の、つながった部分を数える
- 「見るだけ」をオフにすると、数えたものに赤い印と、白い札の上の黒い番号をつける（「カウント N 個」のグループ）
- 小さすぎる部分ははずし、ほかよりずっと大きい部分は「くっついているかも」と知らせる

決まり
- AI ではない。外部のライブラリは使わない（つながりを数える部分は core.countblob）
- 元のレイヤーと選択範囲は変えない。足すのはグループ 1 つ。既定は「見るだけ」
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import countblob, gimp_io, safety

PROC = "plug-in-gpm-count"
PLUG_IN_BINARY = "gpm-count"
FIELDS = ["mode", "threshold", "min-area", "connectivity", "label-size", "preview"]
MODES = {"dark": "暗いもの", "light": "明るいもの", "selection": "選択範囲"}


def read_gray(image, mode, s):
    """数える画素（1 画素 1 バイト）。s 倍に縮めて読む。"""
    w, h = image.get_width() // s, image.get_height() // s
    rect = Gegl.Rectangle.new(0, 0, w, h)
    if mode == "selection":
        if Gimp.Selection.is_empty(image):
            raise ValueError("選択範囲がありません。数えたいものを選んでから使ってください")
        buf = image.get_selection().get_buffer()
        return bytes(buf.get(rect, 1.0 / s, "Y u8", Gegl.AbyssPolicy.NONE)), w, h
    dup = image.duplicate()
    try:
        gimp_io.flatten_onto(dup, "#FFFFFF")
        if s > 1:
            dup.scale(w, h)                       # 先に複製を縮める（倍率 1/s で読むと、全部 0 になった）
        buf = dup.get_layers()[0].get_buffer()
        return bytes(buf.get(rect, 1.0, "Y' u8", Gegl.AbyssPolicy.NONE)), w, h
    finally:
        dup.delete()


def draw(image, blobs, s, total, label_size=0):
    """赤い印と、白い札の上の黒い番号を、グループ 1 つにまとめて足す。選択範囲は元に戻す。"""
    saved = Gimp.Selection.save(image)
    W, H = image.get_width(), image.get_height()
    group = Gimp.GroupLayer.new(image, f"カウント {total} 個")
    image.insert_layer(group, None, 0)
    marks = Gimp.Layer.new(image, "印", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    image.insert_layer(marks, group, 0)
    plate = Gimp.Layer.new(image, "番号の札", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    image.insert_layer(plate, group, 0)
    r = max(3, min(W, H) // 100)
    Gimp.Selection.none(image)
    for b in blobs:
        image.select_ellipse(Gimp.ChannelOps.ADD, b.cx * s - r, b.cy * s - r, 2 * r, 2 * r)
    fill(marks, "#e01010")
    font = Gimp.Font.get_by_name("Sans-serif Bold") or Gimp.Font.get_by_name("Sans-serif")
    size = float(label_size) if label_size else max(14.0, 3.0 * r)
    Gimp.Selection.none(image)
    for n, b in enumerate(blobs, 1):
        t = Gimp.TextLayer.new(image, str(n), font, size, Gimp.Unit.pixel())
        image.insert_layer(t, group, 0)
        t.set_color(Gegl.Color.new("#000000"))
        x = max(0, min(int((b.x1 + 1) * s) + 3, W - t.get_width()))   # かたまりの外の右。キャンバスの中におさめる
        y = max(0, min(int(b.cy * s - t.get_height() / 2), H - t.get_height()))
        t.set_offsets(x, y)
        image.select_rectangle(Gimp.ChannelOps.ADD, max(0, x - 2), y, t.get_width() + 4, t.get_height())
    fill(plate, "#ffffff")                        # 番号の下に白い札
    image.select_item(Gimp.ChannelOps.REPLACE, saved)
    image.remove_channel(saved)
    return group


def fill(layer, color):
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()


def count(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "数を数える", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        mode, conn = g("mode"), int(g("connectivity"))
        w, h = image.get_width(), image.get_height()
        safety.check_image_size(w, h)
        s = countblob.analysis_scale(w, h)
        gray, aw, ah = read_gray(image, mode, s)
        if mode == "selection":
            t, mask = 128, countblob.make_mask(gray, 128, dark=False)
        else:
            t = g("threshold") or countblob.otsu(gray)
            mask = countblob.make_mask(gray, t, dark=(mode == "dark"))
        blobs = countblob.components(mask, aw, ah, conn)
        min_px = max(1, round(g("min-area") / (s * s)))
        kept, removed = countblob.drop_small(blobs, min_px)
        kept = countblob.number_order(kept)
        how = f"しきい値 {t}（{'自動' if not g('threshold') and mode != 'selection' else '指定'}）、" if mode != "selection" else ""
        lines = [f"数えた：{len(kept)} 個（{MODES[mode]}、{how}{conn} 方向。{g('min-area')} 画素より小さい {removed} 個ははずした）"]
        if s > 1:
            lines.append(f"大きい画像なので、1/{s} に縮めて数えました")
        for i in countblob.suspects(kept):
            k = kept[i - 1]
            lines.append(f"{i} 番はほかの 1.8 倍以上の大きさです（くっついた 2 つ以上かもしれません。位置 {round(k.cx * s)}, {round(k.cy * s)}）")
        if g("preview"):
            lines.insert(0, "まだ印をつけていません（「見るだけ」をオフにすると、印と番号のレイヤーを足します）")
        else:
            if len(kept) > countblob.MAX_LABELS:
                raise ValueError(f"{len(kept)} 個は多すぎて番号をつけられません（{countblob.MAX_LABELS} 個まで）。しきい値か、はずす大きさを変えてください")
            image.undo_group_start()
            try:
                draw(image, kept, s, len(kept), g("label-size"))
            finally:
                image.undo_group_end()
            lines.insert(0, f"「カウント {len(kept)} 個」のグループに、印と番号を足しました")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:40]))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Count(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, count, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("数を数える...")
        procedure.add_menu_path("<Image>/Layer/GPM")              # 印と番号のレイヤーを足すツールは「レイヤー」
        procedure.set_documentation("暗いもの・明るいもの・選択範囲の、つながった部分を数えます",
                                    "既定は見るだけ。オフにすると印と番号のレイヤーを足します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        mode = Gimp.Choice.new()
        mode.add("dark", 0, "白っぽい地の上の暗いもの", "")
        mode.add("light", 1, "黒っぽい地の上の明るいもの", "")
        mode.add("selection", 2, "選択範囲（色域を指定などで選んだもの）", "")
        procedure.add_choice_argument("mode", "数えるもの", None, mode, "dark", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("threshold", "しきい値（1〜255。0 なら自動）", None, 0, 255, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("min-area", "これより小さいものははずす（画素）", None, 1, 1000000, 20,
                                   GObject.ParamFlags.READWRITE)
        conn = Gimp.Choice.new()
        conn.add("8", 0, "8 方向（ななめもつながる）", "")
        conn.add("4", 1, "4 方向（上下左右だけ）", "")
        procedure.add_choice_argument("connectivity", "つながり", None, conn, "8", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("label-size", "番号の字の大きさ（画素。0 なら画像に合わせる）", None, 0, 200, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "印をつけずに、数だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Count.__gtype__, sys.argv)
