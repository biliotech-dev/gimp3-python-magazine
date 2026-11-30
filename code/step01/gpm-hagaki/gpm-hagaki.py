#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-14：年賀状・はがきの裏面のひな形（100×148mm、塗り足しと内側の目安つき）

すること
- はがきの大きさ（100×148mm）に、まわりの塗り足しを足した新しい画像を作る
- 仕上がりの線と、文字や顔を入れておく範囲を「ガイド」で示す（ガイドは書き出さない）
- 写真を選ぶと、向きの情報どおりに回してから、塗り足しまで覆う（または内側に収める）
- 保存先を選ぶと、仕上がりの大きさか、塗り足しを含めた大きさで、PNG か PDF を書き出す

セキュリティと決まり
- 写真は、選んだ1ファイルだけを読む。リンクは読まない。開く前に大きさを確かめる（T03）
- 写真の EXIF・位置情報は、新しい画像に持ちこまない。書き出しにもメタデータを入れない（T04）
- 宛名面（住所・名前）は作らない。住所と名前は個人情報なので、このツールには載せない。住所録は読まない
- 書き出しは保存先の直下に、上書きせずに書く（T05・T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import export, gimp_io, paper, text

PLUG_IN_PROC = "plug-in-gpm-hagaki"
PLUG_IN_BINARY = "gpm-hagaki"
GUIDE_LAYER = "ガイド（書き出さない）"
TRIM_COLOR, SAFE_COLOR = "#E0245E", "#1DA1F2"


def check_photo(path):
    """写真のファイルを確かめる。リンク・画像でない拡張子・大きすぎるファイルは断る。"""
    p = Path(path)
    if p.is_symlink():
        raise ValueError("リンクの写真は読みません。元のファイルを選んでください")
    if not p.is_file():
        raise ValueError("写真のファイルが見つかりません")
    if p.suffix.lower() not in export.IMAGE_EXTS:
        raise ValueError("写真は PNG・JPEG・WebP などの画像を選んでください")
    if p.stat().st_size > export.MAX_FILE_BYTES:
        raise ValueError("写真のファイルが大きすぎます")
    return p


def add_photo(img, path, box, fit):
    """写真を開いて回し、box（x, y, w, h）を覆う（cover）か、中に収める（contain）。"""
    src, _info = gimp_io.open_checked(path)
    try:
        gimp_io.apply_orientation(src)        # スマホの写真が横倒しにならないように
        gimp_io.to_rgb(src)
        gimp_io.merge_layers(src)
        bx, by, bw, bh = box
        size = paper.cover_size if fit == "cover" else paper.contain_size
        w, h, ox, oy = size(src.get_width(), src.get_height(), bw, bh)
        scale = w / src.get_width()
        gimp_io.scale_to(src, w, h)
        layer = Gimp.Layer.new_from_drawable(src.get_layers()[0], img)   # 画素だけを持ってくる
        img.insert_layer(layer, None, 0)
        layer.set_name("写真")
        layer.set_offsets(bx + ox, by + oy)
    finally:
        src.delete()                          # EXIF・位置情報ごと、開いた写真を捨てる
    return layer, scale


def frame_rects(r, t):
    return [paper.Rect(r.x, r.y, r.w, t), paper.Rect(r.x, r.y + r.h - t, r.w, t),
            paper.Rect(r.x, r.y, t, r.h), paper.Rect(r.x + r.w - t, r.y, t, r.h)]


def add_guides(img, plan, dpi):
    layer = Gimp.Layer.new(img, GUIDE_LAYER, plan.width, plan.height, Gimp.ImageType.RGBA_IMAGE, 100,
                           Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    t = paper.line_px(0.2, dpi)
    for rects, color in ((frame_rects(plan.trim, t), TRIM_COLOR), (frame_rects(plan.safe, t), SAFE_COLOR)):
        Gimp.Selection.none(img)
        for r in rects:
            img.select_rectangle(Gimp.ChannelOps.ADD, r.x, r.y, r.w, r.h)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            layer.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
    Gimp.Selection.none(img)
    for r in (plan.trim, plan.safe):          # GIMP のガイド線（画面だけに出る。書き出されない）
        img.add_vguide(r.x)
        img.add_vguide(r.x + r.w)
        img.add_hguide(r.y)
        img.add_hguide(r.y + r.h)
    return layer


def make_card(landscape, dpi, bleed, safe, background, photo, fit):
    plan = paper.card_plan(landscape, dpi, bleed, safe)
    img = Gimp.Image.new(plan.width, plan.height, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        img.set_resolution(dpi, dpi)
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
        if photo is not None:
            if fit == "cover":                # 塗り足しまで覆う（切られても白いふちが出ない）
                box = (0, 0, plan.width, plan.height)
            else:                             # 内側の範囲に全体を収める
                s = plan.safe
                box = (s.x, s.y, s.w, s.h)
            _, scale = add_photo(img, photo, box, fit)
        else:
            scale = None
        add_guides(img, plan, dpi)
        img.undo_enable()
        return img, plan, scale
    except Exception:
        img.delete()
        raise


def export_card(img, plan, out_dir, stem, fmt, area):
    out_dir = export.check_out_dir(out_dir)
    out = export.reserve_output(out_dir, export.output_name(Path(stem), fmt))
    guides = [l for l in img.get_layers() if l.get_name() == GUIDE_LAYER]
    shown = [l.get_visible() for l in guides]
    dup = None
    try:
        for l in guides:
            l.set_visible(False)              # ガイドは書き出さない
        dup = gimp_io.visible_copy(img, fmt)
        if area == "trim":                    # 仕上がりの大きさに切る
            t = plan.trim
            dup.crop(t.w, t.h, t.x, t.y)
        if fmt == "pdf":
            gimp_io.export_pdf(dup, out)
        else:
            gimp_io.export_image(dup, out, fmt)
    except Exception:
        export.release_output(out)
        raise
    finally:
        for l, v in zip(guides, shown):
            l.set_visible(v)
        if dup is not None:
            dup.delete()
    return out


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "はがきのひな形",
                                   ["orientation", "dpi", "bleed-mm", "safe-mm", "background",
                                    "photo-file", "photo-fit", "export-area", "format", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        landscape = config.get_property("orientation") == "landscape"
        dpi = paper.check_dpi(config.get_property("dpi"))
        background = text.check_color(config.get_property("background"))
        photo = gimp_io.gfile_to_path(config.get_property("photo-file"))
        if photo is not None:
            photo = check_photo(photo)
        img, plan, scale = make_card(landscape, dpi, config.get_property("bleed-mm"),
                              config.get_property("safe-mm"), background, photo,
                              config.get_property("photo-fit"))
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        out = None
        if out_dir is not None:
            area = config.get_property("export-area")
            stem = "hagaki-" + ("yoko" if landscape else "tate") + "-" + area
            out = export_card(img, plan, out_dir, stem, config.get_property("format"), area)
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
    note = ""
    if scale is not None and scale > 1.0:     # 足りない画素を、拡大で埋めた
        note = f"\n写真を {scale:.1f} 倍に拡大しました。印刷すると、ぼやけて見えることがあります"
    Gimp.message("はがきのひな形を作りました" + (f"：{out.name}" if out else "") + note)
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    return rv


class Hagaki(Gimp.PlugIn):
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
        procedure.set_menu_label("はがきのひな形（年賀状）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("はがき（100×148mm）の裏面のひな形を、塗り足しと内側の目安つきで作ります",
                                    "宛名面は作りません。写真の位置情報は持ちこみません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        ori = Gimp.Choice.new()
        ori.add("portrait", 0, "縦", "")
        ori.add("landscape", 1, "横", "")
        procedure.add_choice_argument("orientation", "向き", None, ori, "portrait", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("dpi", "解像度（dpi）", None, paper.MIN_DPI, paper.MAX_DPI, 300,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("bleed-mm", "塗り足し（mm。目安。印刷所の指定に合わせる）", None, 0.0, 5.0, 3.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("safe-mm", "内側の余白（mm。目安。文字や顔を入れない幅）", None, 0.0, 15.0, 5.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "背景の色（#RRGGBB）", None, "#FFFFFF",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("photo-file", "写真（空なら入れない）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        fit = Gimp.Choice.new()
        fit.add("cover", 0, "塗り足しまで覆う", "")
        fit.add("contain", 1, "内側に全体を収める", "")
        procedure.add_choice_argument("photo-fit", "写真の置き方", None, fit, "cover", GObject.ParamFlags.READWRITE)
        area = Gimp.Choice.new()
        area.add("trim", 0, "仕上がりの大きさ（家で印刷）", "")
        area.add("bleed", 1, "塗り足しを含める（印刷所へ）", "")
        procedure.add_choice_argument("export-area", "書き出す範囲", None, area, "trim", GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("png", 0, "PNG", "")
        fmt.add("pdf", 1, "PDF", "")
        procedure.add_choice_argument("format", "書き出す形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先（空なら書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Hagaki.__gtype__, sys.argv)
