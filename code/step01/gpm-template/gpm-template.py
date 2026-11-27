#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-24：ひな形（チラシ・SNS の新しい画像を、ガイドとレイヤーの組み立てつきで作る）

すること
- チラシ（A4・B5・A3・B4。B 列は日本の JIS）：仕上がりの大きさに、まわりの塗り足しをつけた画像を作る
- SNS（公式の説明に数字があるものだけ）：その大きさの画像を作る
- GIMP のガイド線を、仕上がりの四辺・安全な範囲の四辺・真ん中に引く
- レイヤーを、上から「文字」（グループ）・「写真」（グループ）・「背景」の順に作る
- 画像に印（パラサイト gpm-template）をつけ、どのひな形から作ったかを残す

セキュリティと決まり
- 新しい画像を作るだけ。開いている画像やファイルは変えない。ファイルを書かない
- 大きさは表にあるものだけ。作る前に画像の大きさの上限を確かめる（T03）
- 塗り足し・余白は目安。印刷所の指定に合わせる
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import gimp_io, template, text

PLUG_IN_PROC = "plug-in-gpm-template"
PLUG_IN_BINARY = "gpm-template"


def make(plan, background):
    img = Gimp.Image.new(plan.width, plan.height, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        if plan.dpi:
            img.set_resolution(plan.dpi, plan.dpi)
            img.set_unit(Gimp.Unit.mm())
        bg = Gimp.Layer.new(img, "背景", plan.width, plan.height, Gimp.ImageType.RGB_IMAGE, 100,
                            Gimp.LayerMode.NORMAL)
        img.insert_layer(bg, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(background))
            bg.fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        for name in reversed(template.GROUPS):          # 下から入れると、上から「文字」「写真」になる
            group = Gimp.GroupLayer.new(img, name)
            img.insert_layer(group, None, 0)
        xs, ys = template.guide_positions(plan)
        for x in xs:
            img.add_vguide(x)
        for y in ys:
            img.add_hguide(y)
        img.attach_parasite(Gimp.Parasite.new(template.TEMPLATE_PARASITE, Gimp.PARASITE_PERSISTENT,
                                              plan.preset.encode("ascii")))
        img.undo_enable()
        return img
    except Exception:
        img.delete()
        raise


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ひな形",
                                   ["preset", "orientation", "dpi", "bleed-mm", "safe-mm", "background"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        plan = template.plan_for(config.get_property("preset"),
                                 config.get_property("orientation") == "landscape",
                                 config.get_property("dpi"), config.get_property("bleed-mm"),
                                 config.get_property("safe-mm"))
        img = make(plan, text.check_color(config.get_property("background")))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    Gimp.message(f"「{plan.label}」のひな形を作りました（{plan.width}x{plan.height}px）。"
                 "ガイドは XCF に保存すると残ります")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    return rv


class Template(Gimp.PlugIn):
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
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_IMAGE)
        procedure.set_menu_label("ひな形（チラシ・SNS）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("チラシや SNS の新しい画像を、ガイドとレイヤーの組み立てつきで作ります",
                                    "チラシは塗り足しつき（目安）。SNS は公式の説明に数字があるものだけ。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        preset = Gimp.Choice.new()
        labels = {"flyer-a4": "チラシ A4", "flyer-b5": "チラシ B5（JIS）", "flyer-a3": "チラシ A3",
                  "flyer-b4": "チラシ B4（JIS）"}
        for i, pid in enumerate(template.preset_ids()):
            label = labels.get(pid) or template.sns_plan(pid).label
            preset.add(pid, i, label, "")
        procedure.add_choice_argument("preset", "ひな形", None, preset, "flyer-a4", GObject.ParamFlags.READWRITE)
        ori = Gimp.Choice.new()
        ori.add("portrait", 0, "縦", "")
        ori.add("landscape", 1, "横", "")
        procedure.add_choice_argument("orientation", "向き（チラシ）", None, ori, "portrait", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("dpi", "解像度（dpi・チラシ）", None, 150, 600, 300, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("bleed-mm", "塗り足し（mm・チラシ。目安。印刷所の指定に合わせる）", None,
                                      0.0, 5.0, 3.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("safe-mm", "内側の余白（mm・チラシ。目安）", None, 0.0, 30.0, 5.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "背景の色（#RRGGBB）", None, "#FFFFFF",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Template.__gtype__, sys.argv)
