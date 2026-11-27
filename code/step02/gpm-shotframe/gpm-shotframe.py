#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-10：おしゃれスクショ（ウィンドウ枠・影・背景）

すること
- 開いているスクショ（見えている状態）を、窓の枠・角の丸み・影・背景つきの、新しい画像にする
  枠：3 つの丸のついた窓／丸のない窓／枠なし。帯の色：明るい／暗い
  背景：2 色のグラデーション（同じ色なら単色）。比率：自動・1:1・4:5・16:9（足して合わせる。切り取らない）
- 背景・影・枠・スクショは別々のレイヤー。あとから色や影の濃さを変えられる

セキュリティと決まり
- 元の画像は変えない。新しい画像を作る（T05）
- 枠や影は飾りで、写っている名前・メールアドレス・通知などを隠さない。隠したいところは、先に不透明な色で
  塗りつぶす（ぼかしだけでは形が残ることがある。2-1）。完了の知らせにも、そう書く（T09・T17）
- 新しい画像には、元の画像のメタデータを持ちこまない（T09）
- 大きさに上限（スクショは 1 辺 8000px、できあがりは 1 辺 12000px まで）（T03）
- 3 つの丸は、ありふれた窓の飾りで、特定の会社のロゴやアイコンは使わない（T16）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, shotframe

PLUG_IN_PROC = "plug-in-gpm-shotframe"
PLUG_IN_BINARY = "gpm-shotframe"
SHADOW_OPACITY = 35.0


def new_layer(img, name, w, h, opacity=100.0):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, opacity, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    return layer


def fill_selection(layer, color):
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)


def build(image, frame, theme, c1, c2, padding, radius, shadow, ratio):
    c1, c2 = shotframe.check_colors(c1, c2)
    if theme not in shotframe.THEMES:
        raise shotframe.FrameError("帯の色が正しくありません")
    dup = gimp_io.visible_copy(image, "png")          # 見えている状態の、メタデータなしのコピー
    try:
        shot_src = dup.get_layers()[0]
        sw, sh = dup.get_width(), dup.get_height()
        p = shotframe.make_plan(sw, sh, frame, padding, radius, shadow, ratio)
        res = Gimp.Image.new(p.width, p.height, Gimp.ImageBaseType.RGB)
        try:
            res.undo_disable()
            Gimp.context_push()
            try:
                Gimp.context_set_antialias(True)
                bg = Gimp.Layer.new(res, "背景", p.width, p.height, Gimp.ImageType.RGB_IMAGE, 100,
                                    Gimp.LayerMode.NORMAL)
                res.insert_layer(bg, None, 0)
                Gimp.context_set_foreground(Gegl.Color.new(c1))
                Gimp.context_set_background(Gegl.Color.new(c2))
                if c1.lower() == c2.lower():
                    bg.fill(Gimp.FillType.FOREGROUND)
                else:
                    Gimp.context_set_gradient_fg_bg_rgb()
                    bg.edit_gradient_fill(Gimp.GradientType.LINEAR, 0.0, False, 1, 0.0, False,
                                          0, 0, p.width, p.height)
                if p.shadow:
                    sd = new_layer(res, "影", p.width, p.height, SHADOW_OPACITY)
                    res.select_round_rectangle(Gimp.ChannelOps.REPLACE, p.x, p.y + p.shadow_dy, p.win_w, p.win_h,
                                               p.radius, p.radius)
                    fill_selection(sd, "#000000")
                    Gimp.Selection.none(res)
                    f = Gimp.DrawableFilter.new(sd, "gegl:gaussian-blur", "影のぼかし")
                    cfg = f.get_config()
                    cfg.set_property("std-dev-x", p.shadow / 2.0)
                    cfg.set_property("std-dev-y", p.shadow / 2.0)
                    sd.merge_filter(f)
                bar_color, line_color = shotframe.THEMES[theme]
                if p.bar:
                    win = new_layer(res, f"窓の枠（{shotframe.THEME_NAMES[theme]}）", p.width, p.height)
                    res.select_round_rectangle(Gimp.ChannelOps.REPLACE, p.x, p.y, p.win_w, p.win_h,
                                               p.radius, p.radius)
                    fill_selection(win, bar_color)
                    res.select_rectangle(Gimp.ChannelOps.REPLACE, p.x, p.y + p.bar - 1, p.win_w, 1)
                    fill_selection(win, line_color)
                    for (dx, dy, d, color) in p.dots:
                        res.select_ellipse(Gimp.ChannelOps.REPLACE, dx, dy, d, d)
                        fill_selection(win, color)
                    Gimp.Selection.none(res)
                shot = Gimp.Layer.new_from_drawable(shot_src, res)
                shot.set_name("スクショ")
                res.insert_layer(shot, None, 0)
                shot.set_offsets(p.x, p.y + p.bar)
                if p.radius:
                    res.select_round_rectangle(Gimp.ChannelOps.REPLACE, p.x, p.y, p.win_w, p.win_h,
                                               p.radius, p.radius)
                    mask = shot.create_mask(Gimp.AddMaskType.SELECTION)    # 下の角を丸くする（画素は消さない）
                    shot.add_mask(mask)
                    Gimp.Selection.none(res)
            finally:
                Gimp.context_pop()
            res.undo_enable()
        except Exception:
            res.delete()
            raise
    finally:
        dup.delete()
    return res, p


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "おしゃれスクショ",
                                   ["frame", "theme", "color1", "color2", "padding", "radius", "shadow", "ratio"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    frame = config.get_property("frame")
    try:
        res, plan = build(image, frame, config.get_property("theme"),
                          config.get_property("color1"), config.get_property("color2"),
                          config.get_property("padding"), config.get_property("radius"),
                          config.get_property("shadow"), config.get_property("ratio"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(res)
    Gimp.message(f"おしゃれスクショ：{shotframe.describe(plan, frame)}。元の画像は変えていません。\n"
                 "枠や影は、写っている名前や通知を隠しません。隠したいところは、先に不透明な色で塗りつぶしてください")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, res))
    return rv


class ShotFrame(Gimp.PlugIn):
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
        procedure.set_menu_label("おしゃれスクショ（枠・影・背景）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("スクショを、窓の枠・角の丸み・影・背景つきの新しい画像にします",
                                    "元の画像は変えません。枠や影は、写っている情報を隠しません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        frame = Gimp.Choice.new()
        for i, key in enumerate(shotframe.FRAMES):
            frame.add(key, i, shotframe.FRAME_NAMES[key], "")
        procedure.add_choice_argument("frame", "枠", None, frame, "dots", GObject.ParamFlags.READWRITE)
        theme = Gimp.Choice.new()
        for i, key in enumerate(shotframe.THEMES):
            theme.add(key, i, shotframe.THEME_NAMES[key], "")
        procedure.add_choice_argument("theme", "帯の色", None, theme, "light", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color1", "背景の色1（左上）", None, "#6EA8FE", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color2", "背景の色2（右下。同じなら単色）", None, "#B197FC",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("padding", "まわりの余白（px）", None, 0, shotframe.MAX_PADDING, 64,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("radius", "角の丸み（px）", None, 0, shotframe.MAX_RADIUS, 12,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("shadow", "影のぼかし（px。0 で影なし）", None, 0, shotframe.MAX_SHADOW, 24,
                                   GObject.ParamFlags.READWRITE)
        ratio = Gimp.Choice.new()
        for i, key in enumerate(shotframe.RATIOS):
            ratio.add(key, i, shotframe.RATIO_NAMES[key], "")
        procedure.add_choice_argument("ratio", "比率", None, ratio, "auto", GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("result", "できた画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ShotFrame.__gtype__, sys.argv)
