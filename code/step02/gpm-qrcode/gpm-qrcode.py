#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-7：QRコードを作って、開いている画像に置く

すること
- 文字（URL など）を QR コードの模様にして、「GPM QRコード」グループの新しいレイヤーとして足す
- 色・1 モジュールの大きさ・置く場所を決められる。真ん中にロゴも置ける（そのときは誤り訂正を H にする）
- 「QRコード」は株式会社デンソーウェーブの登録商標

セキュリティと決まり
- 模様は gpm_core/qr.py（標準ライブラリだけ）で作る。外部ライブラリは使わない（T02）
- 制御文字と「javascript:」などで始まる文字は断る。入れた文字はレイヤーの名前に書いて、目で確かめられるようにする
- 明暗が逆・色の差が小さい組み合わせは断る（読み取りの目安。読めることの保証ではない。T17）
- ロゴは開く前に大きさを確かめる（T03）。ロゴの大きさに上限をつける
- 画素は足すだけ。グループを消せば元どおり（T05）。ネットにつながない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import gimp_io, qr, watermark

PLUG_IN_PROC = "plug-in-gpm-qrcode"
PLUG_IN_BINARY = "gpm-qrcode"
GROUP_NAME = "GPM QRコード"
POSITIONS = [p for p in watermark.POSITIONS if p != "tile"]
MAX_LOGO_SIDE = 4000


def add_qrcode(img, text, level, module_px, dark, light, position, margin, logo_path, logo_pct):
    """img のいちばん上に「GPM QRコード」グループを足して、(グループ, QR) を返す。"""
    qr.check_colors(dark, light)
    module_px = qr.check_module_px(module_px)
    if logo_path is not None:
        logo_pct = qr.check_logo_pct(logo_pct)
        level = "H"                                  # ロゴで隠れるぶんを、誤り訂正で補う
    code = qr.encode(text, level)
    side = qr.side_px(code, module_px)
    W, H = img.get_width(), img.get_height()
    if side > W or side > H:
        raise ValueError(f"QRコード（{side}px）が画像（{W}x{H}）より大きくなります。1 モジュールの大きさを小さくしてください")
    margin_px = watermark.pct_px(min(W, H), margin) if margin else 0
    x, y = watermark.anchor_xy(W, H, side, side, position, margin_px)
    if x < 0 or y < 0:
        raise ValueError("余白が大きすぎて、QRコードが画像からはみ出します")
    mods = [row[:] for row in code.modules]
    box = None
    if logo_path is not None:
        s, k = qr.logo_box(code, logo_pct)
        for yy in range(s, s + k):                   # ロゴの下は、明るい色の四角にする
            for xx in range(s, s + k):
                mods[yy][xx] = False
        box = (s, k)
    drawn = qr.QR(code.text, code.level, code.version, code.mask, mods)

    group = Gimp.GroupLayer.new(img, GROUP_NAME)
    img.insert_layer(group, None, 0)
    try:
        layer = Gimp.Layer.new(img, f"QR：{qr_preview(code.text)}", side, side, Gimp.ImageType.RGBA_IMAGE,
                               100, Gimp.LayerMode.NORMAL)
        img.insert_layer(layer, group, 0)
        buf = layer.get_buffer()
        buf.set(Gegl.Rectangle.new(0, 0, side, side), "R'G'B'A u8",
                qr.rgba_bytes(drawn, module_px, dark, light))
        buf.flush()
        layer.set_offsets(x, y)
        layer.update(0, 0, side, side)
        if box is not None:
            s, k = box
            inner = (k - 2) * module_px              # まわり 1 モジュールは明るいまま残す
            logo_img, _ = gimp_io.open_checked(logo_path, max_side=MAX_LOGO_SIDE)
            try:
                gimp_io.to_rgb(logo_img)
                gimp_io.merge_layers(logo_img)
                logo = Gimp.Layer.new_from_drawable(logo_img.get_layers()[0], img)
            finally:
                logo_img.delete()
            img.insert_layer(logo, group, 0)
            logo.set_name("ロゴ")
            if not logo.has_alpha():
                logo.add_alpha()
            lw, lh = logo.get_width(), logo.get_height()
            f = inner / max(lw, lh)
            nw, nh = max(1, round(lw * f)), max(1, round(lh * f))
            logo.scale(nw, nh, False)
            ox = x + (qr.QUIET + s + 1) * module_px + (inner - nw) // 2
            oy = y + (qr.QUIET + s + 1) * module_px + (inner - nh) // 2
            logo.set_offsets(ox, oy)
        return group, code
    except Exception:
        img.remove_layer(group)                     # 作りかけは残さない
        raise


def qr_preview(text, limit=40):
    """レイヤーの名前に書く文字（長いときは途中まで）。"""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "QRコード",
                                   ["text", "level", "module-size", "dark-color", "light-color", "position",
                                    "margin", "logo-file", "logo-size"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        image.undo_group_start()
        try:
            group, code = add_qrcode(image, config.get_property("text"), config.get_property("level"),
                                     config.get_property("module-size"), config.get_property("dark-color"),
                                     config.get_property("light-color"), config.get_property("position"),
                                     config.get_property("margin"),
                                     gimp_io.gfile_to_path(config.get_property("logo-file")),
                                     config.get_property("logo-size"))
        finally:
            image.undo_group_end()
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.displays_flush()
    Gimp.message(f"「{GROUP_NAME}」を足しました（{qr.describe(code)}）。入れた文字：{code.text}\n"
                 "印刷や公開の前に、スマートフォンで読み取れるか確かめてください")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, group))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, code.version))
    return rv


class QRCode(Gimp.PlugIn):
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
        procedure.set_menu_label("QRコード...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("文字（URL など）を QR コードにして、新しいレイヤーとして置きます",
                                    "外部ライブラリを使わずに模様を作ります。読み取れるかは、必ずスマートフォンで確かめてください。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("text", "入れる文字（URL など）", None, "https://example.com/",
                                      GObject.ParamFlags.READWRITE)
        level = Gimp.Choice.new()
        for i, l in enumerate(qr.LEVELS):
            level.add(l, i, qr.LEVEL_NAMES[l], "")
        procedure.add_choice_argument("level", "誤り訂正のレベル（ロゴありは H）", None, level, "M",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("module-size", "1 モジュールの大きさ（px）", None, 1, 40, 8,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("dark-color", "模様の色（#RRGGBB）", None, "#000000",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("light-color", "背景の色（#RRGGBB）", None, "#FFFFFF",
                                      GObject.ParamFlags.READWRITE)
        pos = Gimp.Choice.new()
        for i, p in enumerate(POSITIONS):
            pos.add(p, i, watermark.POSITION_NAMES[p], "")
        procedure.add_choice_argument("position", "置く場所", None, pos, "bottom-right",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("margin", "端からの余白（短い辺の %）", None, 0, 20, 3,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("logo-file", "真ん中のロゴ（なくてもよい）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("logo-size", f"ロゴの大きさ（模様の幅の %、{qr.LOGO_MIN}〜{qr.LOGO_MAX}）", None,
                                   qr.LOGO_MIN, qr.LOGO_MAX, 20, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("group", "足したグループ", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("version", "型番", None, 1, qr.MAX_VERSION, 1, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(QRCode.__gtype__, sys.argv)
