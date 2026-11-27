#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-51：YouTube のサムネイルの型（切り抜いた人物＋縁取りの太い文字＋背景）

すること
- 切り抜いた人物の PNG（ステップ3-4 で作ったもの）と、1〜2 行の文字から、16:9 の新しい画像を作る
- 文字は左の枠に収まるいちばん大きい大きさにする。縁取りの太さは文字の大きさの 10%
- 人物は高さで合わせて右下に置く。背景は 2 色をななめに分ける
- 「作って書き出す」にすると、別の名前で書き出す（上書きしない）。メタデータは入れない

セキュリティと決まり
- AI は呼ばない。人物は、もう切り抜いた PNG を読むだけ（T02）
- 読む前に PNG の頭で大きさを確かめる。リンクのファイルは読まない。書き出しは予約した名前だけ（T05）
- 書き出すファイルに位置情報などのメタデータを入れない（T09）
- 人物の写真・書体の使ってよい範囲は、使う人が確かめる（T16）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, Gio, GLib, GObject

from gpm_core import export, gimp_io, text, thumbnail as T
from gpm_core.safety import check_image_size, chosen_base

PROC = "plug-in-gpm-thumbnail"
PLUG_IN_BINARY = "gpm-thumbnail"
FONT = "Noto Sans CJK JP Bold"
FIELDS = ["person-file", "line1", "line2", "size", "text-color", "outline-color", "bg-color", "bg-color2",
          "font", "format", "output-folder", "name", "mode"]
MAX_FILE = 100 * 1024 * 1024


def fill(img, layer, color):
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()


def person_path(f):
    p = gimp_io.gfile_to_path(f)
    if p is None:
        raise T.ThumbError("人物の PNG を選んでください")
    if p.is_symlink() or not p.is_file():
        raise T.ThumbError("人物の PNG が見つかりません（リンクは使えません）")
    if p.stat().st_size > MAX_FILE:
        raise T.ThumbError("人物の PNG が大きすぎます（100MB まで）")
    with open(p, "rb") as fh:
        pw, ph = T.png_size(fh.read(24))
    check_image_size(pw, ph)
    return p


def load_person(img, path):
    layer = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(path)))
    layer.set_name("人物")
    pw, ph = layer.get_width(), layer.get_height()
    if not layer.has_alpha():
        T.check_cut(b"\xff")
    s = min(1.0, 256 / max(pw, ph))
    w, h = max(1, int(pw * s)), max(1, int(ph * s))
    alpha = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), s, "A u8", Gegl.AbyssPolicy.NONE))
    share = T.check_cut(alpha)
    return layer, pw, ph, share


def measure_with(font):
    return lambda s, size: Gimp.text_get_extents_font(s, float(size), font)[1]


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise T.ThumbError(f"書体「{name}」が見つかりません")
    return font


def draw(W, H, path, lines, font, size, colors):
    fg, edge, bg1, bg2 = colors
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    base = Gimp.Layer.new(img, "背景", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, 0)
    fill(img, base, bg1)
    img.select_polygon(Gimp.ChannelOps.REPLACE, [W * 0.55, 0, W, 0, W, H, W * 0.40, H])
    fill(img, base, bg2)
    Gimp.Selection.none(img)
    person, pw, ph, share = load_person(img, path)
    img.insert_layer(person, None, 0)
    b = T.person_box(pw, ph, W, H)
    person.scale(b.w, b.h, False)
    person.set_offsets(b.x, b.y)
    group = Gimp.GroupLayer.new(img, "文字")
    img.insert_layer(group, None, 0)
    rim = Gimp.Layer.new(img, "縁取り", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(rim, group, 0)
    box, t = T.text_box(W, H), T.outline_px(size)
    total = len(lines) * size * T.LINE_GAP
    y = box.y + (box.h - total) / 2
    layers = []
    for i, s in enumerate(lines):
        tl = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
        img.insert_layer(tl, group, 0)
        tl.set_color(Gegl.Color.new(fg))
        tl.set_offsets(box.x + t, round(y + i * size * T.LINE_GAP))
        layers.append(tl)
    for i, tl in enumerate(layers):
        img.select_item(Gimp.ChannelOps.REPLACE if i == 0 else Gimp.ChannelOps.ADD, tl)
    Gimp.Selection.grow(img, t)
    fill(img, rim, edge)
    Gimp.Selection.none(img)
    img.undo_enable()
    return img, b, share


def make(person_file, line1, line2, size_key, colors, font_name, fmt, out_dir, name, mode):
    if mode not in T.MODES:
        raise T.ThumbError("することの選び方がちがいます")
    if fmt not in T.FORMATS:
        raise T.ThumbError("形式の選び方がちがいます")
    W, H = T.size_of(size_key)
    lines = T.check_title(line1, line2)
    colors = T.check_colors(*colors)
    name = text.check_user_text("保存する名前", name, 60)
    path = person_path(person_file)
    font = get_font(font_name)
    size = T.fit_size(lines, T.text_box(W, H), measure_with(font))
    if size is None:
        T.plan(W, H, lines, None, None, colors[0], colors[1])
    if mode == "preview":
        tmp = Gimp.Image.new(8, 8, Gimp.ImageBaseType.RGB)
        try:
            _l, pw, ph, share = load_person(tmp, path)
        finally:
            tmp.delete()
        out = T.plan(W, H, lines, size, T.person_box(pw, ph, W, H), colors[0], colors[1])
        return None, None, out + [f"人物の透明な所 {share * 100:.0f}%"]
    if out_dir is None:
        raise T.ThumbError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    img, b, share = draw(W, H, path, lines, font, size, colors)
    out = T.plan(W, H, lines, size, b, colors[0], colors[1]) + [f"人物の透明な所 {share * 100:.0f}%"]
    target = export.reserve_output(dst, f"{name}{T.FORMATS[fmt]}")
    flat = img.duplicate()
    try:
        flat.flatten()
        gimp_io.export_image(flat, target, fmt, quality=90)
    except Exception:
        export.release_output(target)
        img.delete()
        raise
    finally:
        flat.delete()
    out.append(f"→ {target.name}")
    out += T.size_notes(target.stat().st_size)
    return img, target, out


def run(procedure, config, data):
    interactive = config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE
    if interactive and not gimp_io.show_dialog(procedure, config, "YouTube のサムネイルの型", FIELDS, PLUG_IN_BINARY):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        img, target, out = make(g("person-file"), g("line1"), g("line2"), g("size"),
                                (g("text-color"), g("outline-color"), g("bg-color"), g("bg-color2")),
                                g("font"), g("format"), gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    if img is not None:
        if interactive:
            Gimp.Display.new(img)
        else:
            img.delete()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, target.name if target else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Thumbnail(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("YouTube のサムネイルを作る...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しい画像を作るので「ファイル」
        procedure.set_documentation("切り抜いた人物の PNG と 1〜2 行の文字から、縁取りの太い文字のサムネイルを作ります",
                                    "最初は見るだけです。書き出すときは別の名前で保存し、上書きしません。AI は使いません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("person-file", "切り抜いた人物（PNG・透明つき）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_string_argument("line1", f"1 行目（{T.LINE_CHARS} 文字まで）", None, "GIMPで", rw)
        procedure.add_string_argument("line2", f"2 行目（空でもよい・{T.LINE_CHARS} 文字まで）", None, "サムネを作る", rw)
        size = Gimp.Choice.new()
        for i, (k, v) in enumerate(T.SIZES.items()):
            size.add(k, i, v[0], "")
        procedure.add_choice_argument("size", "大きさ", None, size, "4k", rw)
        procedure.add_string_argument("text-color", "文字の色（#RRGGBB）", None, "#FFE600", rw)
        procedure.add_string_argument("outline-color", "縁取りの色（#RRGGBB）", None, "#111111", rw)
        procedure.add_string_argument("bg-color", "背景の色 1（#RRGGBB）", None, "#C62828", rw)
        procedure.add_string_argument("bg-color2", "背景の色 2（#RRGGBB）", None, "#6A1B9A", rw)
        procedure.add_string_argument("font", "書体の名前", None, FONT, rw)
        fmt = Gimp.Choice.new()
        fmt.add("png", 0, "PNG", "")
        fmt.add("jpeg", 1, "JPEG", "")
        procedure.add_choice_argument("format", "形式", None, fmt, "jpeg", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("name", "保存する名前（.png か .jpg がつく）", None, "サムネイル", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(T.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出したファイルの名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Thumbnail.__gtype__, sys.argv)
