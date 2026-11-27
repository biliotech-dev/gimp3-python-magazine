#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-4：設定違いのバリエーション一覧（仮想コピー）

すること
- 開いている画像に、1つの調整（明るさ・コントラスト・彩度・温かみ・露出）を強さを変えてあて、
  1枚の一覧の画像（新しい画像）にして見比べる。強さ 0（元のまま）は、書かなくても必ず入れる
- 「仮想コピー」をオンにすると、元の大きさの画像を別に作り、強さごとのレイヤーを重ねる。
  調整はレイヤーに「あとから変えられるフィルター」としてつけるので、強さをあとで直せる

セキュリティと決まり
- 開いている画像は変えない（見えている状態のコピーを使う）
- 調整の種類は表にあるものだけ。強さは -100〜100 の整数、9 個まで（T05）
- 作る前に大きさを確かめる。仮想コピーは画素の合計にも上限をつける（T03）
- 見出しの文字は、いま選ばれているフォントで書く。フォントは同梱しない
- ファイルには書かない。ネットにつながない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import adjust, gimp_io, layout, variations

PLUG_IN_PROC = "plug-in-gpm-variations"
PLUG_IN_BINARY = "gpm-variations"


def add_adjust(layer, kind, strength, merge):
    """layer に調整をつける。merge が True なら画素に焼きつけ、False ならあとから変えられる形で残す。"""
    if strength == 0:
        return
    op, params = adjust.preset_params(kind, strength)
    f = Gimp.DrawableFilter.new(layer, op, adjust.adjust_name(kind, strength))
    cfg = f.get_config()
    for key, value in params:
        cfg.set_property(key, value)
    if merge:
        layer.merge_filter(f)
    else:
        layer.append_filter(f)


def make_sheet(base, kind, strengths, thumb, columns, labels):
    w, h = layout.fit_long_edge(base.get_width(), base.get_height(), thumb)      # 縮めるだけ
    small = base.duplicate()
    try:
        gimp_io.scale_to(small, w, h)
        src_layer = small.get_layers()[0]
        size = max(12, min(32, w // 18))
        label_h = size * 2 if labels else 0
        cols = columns or variations.auto_columns(len(strengths))
        grid = layout.grid_layout(len(strengths), cols, w, h, gap=16, margin=24, label_height=label_h)
        sheet = Gimp.Image.new(grid.sheet_width, grid.sheet_height, Gimp.ImageBaseType.RGB)
        try:
            sheet.undo_disable()
            bg = Gimp.Layer.new(sheet, "下地", grid.sheet_width, grid.sheet_height, Gimp.ImageType.RGB_IMAGE,
                                100, Gimp.LayerMode.NORMAL)
            sheet.insert_layer(bg, None, 0)
            bg.fill(Gimp.FillType.WHITE)
            font = Gimp.context_get_font()          # いま選ばれているフォント。フォントは同梱しない
            Gimp.context_push()
            try:
                Gimp.context_set_foreground(Gegl.Color.new("#000000"))
                for s, (cx, cy) in zip(strengths, grid.cells):
                    name = variations.variant_label(kind, s)
                    layer = Gimp.Layer.new_from_drawable(src_layer, sheet)
                    sheet.insert_layer(layer, None, 0)
                    layer.set_name(name)
                    layer.set_offsets(cx, cy + label_h)
                    add_adjust(layer, kind, s, merge=True)
                    if labels:
                        text = Gimp.TextLayer.new(sheet, name, font, float(size), Gimp.Unit.pixel())
                        sheet.insert_layer(text, None, 0)
                        text.set_offsets(cx, cy + size // 4)
            finally:
                Gimp.context_pop()
            sheet.undo_enable()
            return sheet
        except Exception:
            sheet.delete()
            raise
    finally:
        small.delete()


def make_copies(base, kind, strengths):
    """元の大きさで、強さごとのレイヤーを重ねた画像。調整はあとから変えられる形で残す。"""
    variations.check_copies_size(base.get_width(), base.get_height(), len(strengths))
    img = base.duplicate()
    try:
        img.undo_disable()
        bottom = img.get_layers()[0]
        bottom.set_name(variations.variant_label(kind, 0))
        for s in strengths:
            if s == 0:
                continue
            layer = bottom.copy()
            img.insert_layer(layer, None, 0)
            layer.set_name(variations.variant_label(kind, s))
            add_adjust(layer, kind, s, merge=False)
            layer.set_visible(False)            # 最初は「元のまま」だけを見せる。目のアイコンで切り替える
        img.undo_enable()
        return img
    except Exception:
        img.delete()
        raise


def make_variations(image, kind, strengths_text, thumb, columns, labels, copies):
    variations.check_kind(kind)
    strengths = variations.parse_strengths(strengths_text)
    if not 64 <= thumb <= 1200:
        raise ValueError("一覧の1マスの長い辺は 64〜1200px です")
    if not 0 <= columns <= 9:
        raise ValueError("列の数は 0（おまかせ）か、1〜9 です")
    base = gimp_io.visible_copy(image, "png")
    try:
        base.undo_disable()
        Gimp.Selection.none(base)       # コピーの選択範囲だけを外す（元の画像の選択範囲はそのまま）
        sheet = make_sheet(base, kind, strengths, thumb, columns, labels)
        try:
            copy_img = make_copies(base, kind, strengths) if copies else None
        except Exception:
            sheet.delete()
            raise
        return sheet, copy_img, strengths
    finally:
        base.delete()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "バリエーション一覧",
                                   ["kind", "strengths", "thumb", "columns", "labels", "copies"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        sheet, copy_img, strengths = make_variations(
            image, config.get_property("kind"), config.get_property("strengths"),
            config.get_property("thumb"), config.get_property("columns"),
            config.get_property("labels"), config.get_property("copies"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(sheet)
        if copy_img:
            Gimp.Display.new(copy_img)
    Gimp.message(f"{len(strengths)} 通りを並べました（{', '.join(f'{s:+d}' if s else '0' for s in strengths)}）"
                 + ("。仮想コピーも作りました" if copy_img else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, sheet))
    rv.insert(2, GObject.Value(Gimp.Image, copy_img))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, len(strengths)))
    return rv


class Variations(Gimp.PlugIn):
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
        procedure.set_menu_label("バリエーション一覧（設定違いを並べる）...")
        procedure.add_menu_path("<Image>/Colors/GPM")
        procedure.set_documentation("1つの調整を、強さを変えてあて、1枚の一覧にして見比べます",
                                    "開いている画像は変えません。強さ 0（元のまま）は必ず入れます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        kind = Gimp.Choice.new()
        for i, k in enumerate(variations.KINDS):
            kind.add(k, i, adjust.PRESETS[k][1], "")
        procedure.add_choice_argument("kind", "調整の種類", None, kind, "brightness", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("strengths", "強さ（-100〜100、9 個まで。0 は自動で入る）", None,
                                      "-40, -20, 20, 40", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("thumb", "一覧の1マスの長い辺（px）", None, 64, 1200, 360,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("columns", "列の数（0 はおまかせ）", None, 0, 9, 0, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("labels", "見出しをつける", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("copies", "仮想コピーも作る（元の大きさ・レイヤーで重ねる）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("sheet", "一覧の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("copies-image", "仮想コピーの画像（作らないときは空）", None, True,
                                         GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "並べた数", None, 0, 9, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Variations.__gtype__, sys.argv)
