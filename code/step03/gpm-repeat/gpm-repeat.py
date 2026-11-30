#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-42：リピート柄（ハーフドロップ・ハーフブリック）を作って確かめる（Illustrator のパターンの「レンガ」の代わり）

すること
- いまの画像（見えているレイヤーをまとめたもの）を 1 枚の柄として、ふつうの並びで敷きつめられる「柄の単位」を新しい画像に作る
  ハーフドロップは幅 2 倍、ハーフブリックは高さ 2 倍。ずらした分のはみ出しは、反対側に回す
- 柄の単位を 3×3 に並べた、確かめの画像も作る
- となり合う端の差（継ぎ目）を、ずらす量の分だけ相手をずらしてくらべ、目安を出す（ステップ2-8 と同じ数えかた）

決まり
- AI ではない。ネット・外部コマンドは使わない。もとの画像は変えない（複製でまとめる）。新しい画像は保存しない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, repeat, seamless

PROC = "plug-in-gpm-repeat"
PLUG_IN_BINARY = "gpm-repeat"
FIELDS = ["layout", "threshold"]


def get(layer, x, y, w, h):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def tile_of(image):
    """見えているレイヤーを、複製の中で 1 枚にまとめる（もとの画像は変えない）。"""
    dup = image.duplicate()
    try:
        if dup.get_base_type() != Gimp.ImageBaseType.RGB:
            dup.convert_rgb()
        if not any(l.get_visible() for l in dup.get_layers()):
            raise ValueError("見えているレイヤーがありません")
        l = dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        l.resize_to_image_size()
        return dup, l
    except Exception:
        dup.delete()
        raise


def lay_out(layer, size, places, name):
    """新しい画像に、layer の複製を places の位置に置き、画像の大きさで切って 1 枚にまとめる。"""
    img = Gimp.Image.new(size[0], size[1], Gimp.ImageBaseType.RGB)
    for x, y in places:
        c = Gimp.Layer.new_from_drawable(layer, img)
        img.insert_layer(c, None, 0)
        c.set_offsets(x, y)
    m = img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    m.resize_to_image_size()
    m.set_name(name)
    return img, m


def seams(layer, layout, threshold):
    W, H = layer.get_width(), layer.get_height()
    dx, dy = repeat.seam_pairs(layout, W, H)
    lr = seamless.seam(get(layer, W - 1, 0, 1, H), repeat.roll(get(layer, 0, 0, 1, H), dx), threshold)
    tb = seamless.seam(get(layer, 0, H - 1, W, 1), repeat.roll(get(layer, 0, 0, W, 1), dy), threshold)
    ix = seamless.inner_mean(lambda i: get(layer, i, 0, 1, H), W)
    iy = seamless.inner_mean(lambda i: get(layer, 0, i, W, 1), H)
    return [seamless.describe("左右の継ぎ目" + (f"（右どなりは {dx}px 下）" if dx else ""), lr, ix),
            seamless.describe("上下の継ぎ目" + (f"（下どなりは {dy}px 右）" if dy else ""), tb, iy)]


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "リピート柄を作る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    made = []
    try:
        layout = g("layout")
        threshold = seamless.check_threshold(g("threshold"))
        w, h = image.get_width(), image.get_height()
        W, H = repeat.unit_size(layout, w, h)
        dup, tile = tile_of(image)
        try:
            lines_seam = seams(tile, layout, threshold)
            unit, u = lay_out(tile, (W, H), repeat.pieces(layout, w, h), f"柄の単位（{repeat.LAYOUT_TEXT[layout]}）")
            made.append(unit)
        finally:
            dup.delete()
        chk, _ = lay_out(u, (3 * W, 3 * H), [(i * W, j * H) for j in range(3) for i in range(3)], "3×3 の確かめ")
        made.append(chk)
        lines = [f"柄の単位を作りました：{repeat.LAYOUT_TEXT[layout]}、柄 {w}×{h} → 単位 {W}×{H}、ずらす量 {repeat.shift_of(layout, w, h)}px",
                 f"3×3 に並べた確かめの画像も作りました（{3 * W}×{3 * H}。どちらも新しい画像で、保存していません。もとの画像は変えていません）"]
        lines += lines_seam + repeat.notes(layout, w, h)
        lines.append("継ぎ目の判定は目安です。3×3 の画像を見て、形のずれも確かめてください")
    except Exception as e:
        for im in made:
            im.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        for im in made:
            Gimp.Display.new(im)
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, made[0]))
    rv.insert(3, GObject.Value(Gimp.Image, made[1]))
    return rv


class Repeat(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("リピート柄を作る（ハーフドロップなど）...")
        procedure.add_menu_path("<Image>/File/GPM")        # 新しい画像を開くツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("いまの画像を 1 枚の柄として、ハーフドロップなどの柄の単位と、3×3 の確かめの画像を作ります",
                                    "もとの画像は変えません。新しい画像は保存しません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        lay = Gimp.Choice.new()
        lay.add("half_drop", 0, "ハーフドロップ（列ごとに縦へ半分）", "柄の単位は幅 2 倍")
        lay.add("half_brick", 1, "ハーフブリック（行ごとに横へ半分）", "柄の単位は高さ 2 倍")
        lay.add("grid", 2, "ふつうの並び", "柄の単位は柄と同じ")
        procedure.add_choice_argument("layout", "並べかた", None, lay, "half_drop", GObject.ParamFlags.READWRITE)
        lo, hi, default = seamless.THRESHOLD
        procedure.add_int_argument("threshold", "継ぎ目の印をつける差", None, lo, hi, default, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("unit", "柄の単位", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("check", "3×3 の確かめ", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Repeat.__gtype__, sys.argv)
