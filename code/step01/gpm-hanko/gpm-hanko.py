#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-12：はんこ風の画像（「済」「確認」のような、プリントに押す印の画像を作る）

すること
- 1〜4文字を、丸か四角の枠の中に、縦書き（右の列から）で並べた新しい画像を作る
- 文字は1文字ずつ、実際に描かれた形を測って、枠の中に収める
- 「かすれ」を選ぶと、ふちを少し散らす（同じ数字を入れれば、同じ結果になる）
- 保存先を選ぶと、透明な背景の PNG も書き出す

セキュリティと決まり
- 文字は 1〜4 文字。制御文字・見えない書式文字・前の文字にくっつく部品は断る
- フォントは、GIMP に入っているものだけを名前で選ぶ。フォントのファイルは読み込まない
- 写真や画像から、はんこを写し取る機能はない（他人の印影を作るツールにしない）
- 新しい画像を作るだけで、開いている画像は変えない
- PNG は保存先の直下に、上書きせずに書く。メタデータは入れない（T04・T05・T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import export, gimp_io, text

PLUG_IN_PROC = "plug-in-gpm-hanko"
PLUG_IN_BINARY = "gpm-hanko"
MIN_SIZE, MAX_SIZE = 120, 2000


def find_font(name):
    font = Gimp.Font.get_by_name(name)
    if font is None:
        low = name.lower()
        near = [f.get_name() for f in Gimp.fonts_get_list("") if low in f.get_name().lower()][:5]
        hint = f"。似た名前：{'、'.join(near)}" if near else ""
        raise ValueError(f"フォント「{name}」は入っていません（太さまで含めた名前で書きます{hint}）")
    return font


def fit_char(img, ch, font, cell, color):
    """1文字を、描かれた形が cell に収まる大きさにして、真ん中に置く。"""
    cx, cy, cw, ch_ = cell
    size = float(ch_) * 0.9                    # 大きすぎてキャンバスの外に出ないよう、少し小さく始める
    layer = Gimp.TextLayer.new(img, ch, font, size, Gimp.Unit.pixel())
    img.insert_layer(layer, None, 0)
    layer.set_color(Gegl.Color.new(color))
    for _ in range(3):                         # 測る → 大きさを直す、を数回
        box = gimp_io.content_bounds(img, layer)
        if box is None:
            raise ValueError(f"「{ch}」は、このフォントでは描けませんでした")
        _, _, bw, bh = box
        k = min(cw / bw, ch_ / bh)
        if 0.98 <= k <= 1.0:
            break
        size *= k * 0.99
        layer.set_font_size(size, Gimp.Unit.pixel())
    ok, lx, ly = layer.get_offsets()
    bx, by, bw, bh = gimp_io.content_bounds(img, layer)
    # 描かれた形の真ん中を、cell の真ん中に合わせる
    layer.set_offsets(lx + (cx + (cw - bw) // 2) - bx, ly + (cy + (ch_ - bh) // 2) - by)
    return layer, round(size, 1)


def make_stamp(chars, font_name, shape, size, color, roughness, seed):
    font = find_font(font_name)
    img = Gimp.Image.new(size, size, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        border = max(3, round(size * 0.06))
        ring = Gimp.Layer.new(img, "枠", size, size, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(ring, None, 0)
        ring.fill(Gimp.FillType.TRANSPARENT)
        m = max(1, round(size * 0.02))          # 外側の余白（かすれで端が切れないように）
        inner = size - 2 * m
        if shape == "circle":
            img.select_ellipse(Gimp.ChannelOps.REPLACE, m, m, inner, inner)
            img.select_ellipse(Gimp.ChannelOps.SUBTRACT, m + border, m + border,
                               inner - 2 * border, inner - 2 * border)
        else:
            img.select_rectangle(Gimp.ChannelOps.REPLACE, m, m, inner, inner)
            img.select_rectangle(Gimp.ChannelOps.SUBTRACT, m + border, m + border,
                                 inner - 2 * border, inner - 2 * border)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            ring.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
        Gimp.Selection.none(img)
        box = text.stamp_inner_box(inner, shape, border)
        box = (box[0] + m, box[1] + m, box[2], box[3])
        sizes = []
        for ch, cell in zip(chars, text.stamp_cells(len(chars), box)):
            _, s = fit_char(img, ch, font, cell, color)
            sizes.append(s)
        stamp = img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        stamp.set_name("はんこ：" + "".join(chars))
        if roughness > 0:
            f = Gimp.DrawableFilter.new(stamp, "gegl:noise-spread", "かすれ")
            cfg = f.get_config()
            cfg.set_property("amount-x", roughness)
            cfg.set_property("amount-y", roughness)
            cfg.set_property("seed", seed)
            f.update()
            stamp.merge_filter(f)
        img.undo_enable()
        return img, sizes
    except Exception:
        img.delete()
        raise


def export_png(img, out_dir, chars):
    out_dir = export.check_out_dir(out_dir)
    gimp_io.strip_metadata(img)
    out = export.reserve_output(out_dir, export.output_name(Path("hanko-" + "".join(chars)), "png"))
    try:
        gimp_io.export_image(img, out, "png")
    except Exception:
        export.release_output(out)
        raise
    return out


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "はんこ風の画像",
                                   ["stamp-text", "font", "shape", "size", "color", "roughness",
                                    "seed", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        chars = text.check_stamp_text(config.get_property("stamp-text"))
        font_name = text.check_font_name("フォント", config.get_property("font"))
        color = text.check_color(config.get_property("color"))
        img, _sizes = make_stamp(chars, font_name, config.get_property("shape"),
                                 config.get_property("size"), color,
                                 config.get_property("roughness"), config.get_property("seed"))
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        out = export_png(img, out_dir, chars) if out_dir is not None else None
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    Gimp.message("はんこ風の画像を作りました" + (f"：{out.name}" if out else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))     # 呼んだ側が、作った画像を受け取れるように
    return rv


class Hanko(Gimp.PlugIn):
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
        procedure.set_menu_label("はんこ風の画像...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("「済」「確認」のような、はんこ風の画像を作ります",
                                    "実在の印鑑の代わりには使えません。他人の印影を作らないでください。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("stamp-text", "文字（1〜4文字）", None, "済",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font", "フォント（太さまで含めた名前）", None, "Serif Bold",
                                      GObject.ParamFlags.READWRITE)
        shape = Gimp.Choice.new()
        shape.add("circle", 0, "丸", "")
        shape.add("square", 1, "四角", "")
        procedure.add_choice_argument("shape", "形", None, shape, "circle", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("size", "大きさ（px）", None, MIN_SIZE, MAX_SIZE, 360,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "色（#RRGGBB）", None, "#C53D43",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("roughness", "かすれ（0 でなし）", None, 0, 8, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("seed", "かすれの番号（同じなら同じ結果）", None, 0, 99999, 1,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "PNG の保存先（空なら書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Hanko.__gtype__, sys.argv)
