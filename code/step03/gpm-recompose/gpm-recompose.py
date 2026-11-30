#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-34：比率を変えた画像を作る（Photoshop の生成再構成の代わり。描き足しはしない）

すること
- 「1:1, 4:5, 9:16」のように比率を入れると、比率ごとに新しい画像を開く
- 「切りぬく」：目立つところ（明るさの変わり目）がいちばん多く入る位置で切りぬく。選択範囲があれば、必ず入れる
- 「広げる」：画像はそのまま真ん中に置き、まわりを画像のふちの平均の色で広げる

決まり
- AI ではない。足りない部分を描き足さない。ネットにはつながない。外のライブラリは使わない（枠の計算は core.recompose）
- 元の画像は変えない。新しい画像を開くだけ（保存はしない）。既定は「見るだけ」
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import decal, gimp_io, recompose, safety

PROC = "plug-in-gpm-recompose"
PLUG_IN_BINARY = "gpm-recompose"
FIELDS = ["ratios", "mode", "preview"]


def analysis(image, s):
    """縮めて平らにした複製の、明るさと RGB。"""
    W, H = image.get_width(), image.get_height()
    aw, ah = max(1, W // s), max(1, H // s)
    dup = image.duplicate()
    try:
        gimp_io.flatten_onto(dup, "#FFFFFF")
        if s > 1:
            dup.scale(aw, ah)
        buf = dup.get_layers()[0].get_buffer()
        rgb = bytes(buf.get(Gegl.Rectangle.new(0, 0, aw, ah), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
    finally:
        dup.delete()
    return rgb, aw, ah


def border_color(rgb, w, h):
    idx = [y * w + x for y in range(h) for x in range(w) if x in (0, w - 1) or y in (0, h - 1)]
    return "#" + "".join(f"{sum(rgb[i * 3 + c] for i in idx) // len(idx):02x}" for c in range(3))


def selection_box(image):
    if Gimp.Selection.is_empty(image):
        return None
    ok, nonempty, x0, y0, x1, y1 = Gimp.Selection.bounds(image)
    return x0, y0, x1, y1


def plan(image, ratios, mode):
    W, H = image.get_width(), image.get_height()
    safety.check_image_size(W, H)
    s = recompose.analysis_scale(W, H)
    rgb, aw, ah = analysis(image, s)
    must = selection_box(image)
    out, lines = [], []
    if mode == "pad":
        color = border_color(rgb, aw, ah)
        for a, b in ratios:
            pw, ph = recompose.pad_size(W, H, a, b)
            try:
                safety.check_image_size(pw, ph)          # 広げたあとの大きさも上限の中か
            except safety.ImageTooLargeError as e:
                raise recompose.RecomposeError(f"{a}:{b} に広げると、{e}。比率を変えるか、先に画像を縮めてください") from None
            out.append(("pad", a, b, pw, ph, (pw - W) // 2, (ph - H) // 2, color))
            lines.append(f"{a}:{b}：{pw}×{ph} のキャンバスに広げる（画像は真ん中、まわりはふちの平均の色 {color}。描き足しはしない）")
        return out, lines
    e = recompose.energy(decal.box_blur(decal.luma(rgb), aw, ah, 2), aw, ah)   # 縮めてぼかす（細かい模様を拾わない）
    total = sum(e) or 1.0
    for a, b in ratios:
        cw, ch = recompose.crop_size(W, H, a, b)
        cwa, cha = max(1, min(aw, round(cw / s))), max(1, min(ah, round(ch / s)))
        m = None if must is None else (must[0] // s, must[1] // s, -(-must[2] // s), -(-must[3] // s))
        if must is not None and ((cw < W and must[2] - must[0] > cw) or (cw == W and must[3] - must[1] > ch)):
            raise recompose.RecomposeError(f"選択範囲が、{a}:{b} の枠（{cw}×{ch}）に入りません")
        if m is not None:
            m = (m[0], m[1], min(m[2], m[0] + cwa) if cw < W else m[2], min(m[3], m[1] + cha) if cw == W else m[3])
        px, py = recompose.best_window(e, aw, ah, cwa, cha, m)
        tie = recompose.window_sum(e, aw, ah, cwa, cha, (aw - cwa) // 2, (ah - cha) // 2) >= recompose.window_sum(e, aw, ah, cwa, cha, px, py) - 1e-6
        x = recompose.to_full(px, aw, cwa, W, cw, tie)        # 真ん中と同じなら、元の大きさで真ん中
        y = recompose.to_full(py, ah, cha, H, ch, tie)
        if must is not None:                                  # 元の大きさでも、選択範囲を必ず入れる
            x = min(max(x, must[2] - cw), must[0]) if cw < W else 0
            y = min(max(y, must[3] - ch), must[1]) if ch < H else 0
        got = recompose.window_sum(e, aw, ah, cwa, cha, px, py) / total
        out.append(("crop", a, b, cw, ch, x, y, None))
        lines.append(f"{a}:{b}：{cw}×{ch} を切りぬく（左上 x={x}, y={y}。目立つところの {got * 100:.0f}% が入る）")
    if must is not None:
        lines.append(f"選択範囲（{must[0]}, {must[1]}）〜（{must[2]}, {must[3]}）は、どの枠にも必ず入れました")
    return out, lines


def make(image, step):
    kind, a, b, w, h, x, y, color = step
    dup = image.duplicate()
    Gimp.Selection.none(dup)
    if kind == "crop":
        dup.crop(w, h, x, y)
    else:
        dup.resize(w, h, x, y)
        bg = Gimp.Layer.new(dup, "まわりの色", w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        dup.insert_layer(bg, None, len(dup.get_layers()))
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            bg.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        for layer in dup.get_layers()[:-1]:
            layer.resize_to_image_size()
    dup.clean_all()
    return dup


def recomp(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "比率を変えた画像を作る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        ratios = recompose.parse_ratios(g("ratios"))
        steps, lines = plan(image, ratios, g("mode"))
        if g("preview"):
            lines.insert(0, "まだ作っていません（「見るだけ」をオフにすると、比率ごとに新しい画像を開きます）")
        else:
            made = [make(image, st) for st in steps]
            if run_mode == Gimp.RunMode.INTERACTIVE:
                for im in made:
                    Gimp.Display.new(im)
            lines.insert(0, f"新しい画像を {len(made)} 枚開きました（元の画像は変えていません。保存はしていません）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Recompose(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, recomp, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("比率を変えた画像を作る...")
        procedure.add_menu_path("<Image>/File/GPM")               # 新しい画像を開くツールは「ファイル」
        procedure.set_documentation("比率ごとに、大事なところを残して切りぬいた（か、まわりを広げた）新しい画像を開きます",
                                    "描き足しはしません。既定は見るだけです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("ratios", "比率（「,」で区切る。6 個まで）", None, "1:1, 4:5, 9:16",
                                      GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        mode.add("crop", 0, "切りぬく（目立つところを残す）", "")
        mode.add("pad", 1, "広げる（まわりをふちの色で）", "")
        procedure.add_choice_argument("mode", "やり方", None, mode, "crop", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "作らずに、枠だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Recompose.__gtype__, sys.argv)
