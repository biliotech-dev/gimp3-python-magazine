#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-39：ブランドキット（Canva のブランドキットの代わり。色・書体・ロゴを JSON で持ち、外れを見つける）

すること
- 「ブランドキットで確かめる...」：開いている画像の文字レイヤー（色・書体・一部だけ変えた色と書体）、
  ベクターレイヤー（塗りと線の色）、ロゴの名前のレイヤー（キットのロゴにつながったリンクレイヤーか）を、キットとくらべる
- 「ブランドキットをパレットに登録...」：キットの色を、GIMP のパレットにする（同じ名前があれば作らない）

決まり
- AI ではない。ネットにつながない。画像は変えない・保存しない。キットは JSON だけ（eval・pickle は使わない）
- 写真やふつうのレイヤーの色は見ない。結果は目安で、合格の印ではない
"""
import os
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
gi.require_version('Babl', '0.1')
gi.require_version('Pango', '1.0')
from gi.repository import Babl, Gegl, Gimp, GLib, GObject, Pango

from gpm_core import brandkit, gimp_io, safety

PROC_CHECK = "plug-in-gpm-brandkit-check"
PROC_PALETTE = "plug-in-gpm-brandkit-palette"
PLUG_IN_BINARY = "gpm-brandkit"
FIELDS_CHECK = ["kit-file", "scope"]
FIELDS_PALETTE = ["kit-file"]


def walk(layers):
    for l in layers:
        yield l
        if l.is_group():
            yield from walk(l.get_children())


def rgb8(color):
    """Gegl の色 → sRGB の 0〜255。ベクターレイヤーの色はリニアの小数で返るので、get_rgba ではなく形式を決めて読む。"""
    b = bytes(color.get_bytes(Babl.format("R'G'B'A u8")).get_data())
    return b[0], b[1], b[2]


def where(l):
    return f"「{safety.clean_text(l.get_name())[:40]}」" + ("（見えない）" if not l.get_visible() else "")


def load(config):
    path = gimp_io.gfile_to_path(config.get_property("kit-file"))
    if path is None:
        raise brandkit.KitError("ブランドキットのファイル（JSON）を選んでください")
    return brandkit.read_kit(path), os.path.realpath(os.path.dirname(str(path)))


def check(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ブランドキットで確かめる", FIELDS_CHECK, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        kit, folder = load(config)
        if config.get_property("scope") == "selected":
            layers = list(walk(drawables))
        else:
            layers = list(walk(image.get_layers()))
        bad, used_c, used_f, raster, seen, notes = [], [], [], 0, 0, []

        def color(what, l, c):
            msg, name = brandkit.judge_color(what, c, kit)
            if msg:
                bad.append(f"{where(l)}：{msg}")
            elif name not in used_c:
                used_c.append(name)

        for l in layers:
            seen += 1
            if l.is_text_layer():
                f = l.get_font().get_name()
                used_f.append(f)
                m = brandkit.judge_font("書体", f, kit)
                if m:
                    bad.append(f"{where(l)}：{m}")
                color("文字の色", l, rgb8(l.get_color()))
                markup = l.get_markup()
                mc = brandkit.read_markup_colors(markup, pango_hex)
                for h in mc["colors"]:
                    color("一部の文字の色", l, brandkit.hex_rgb(h))
                if mc["unread"]:
                    notes.append(f"{where(l)}：読めなかった文字の色の書き方 " + "・".join(mc["unread"]) + "（くらべていません）")
                if mc["background"]:
                    notes.append(f"{where(l)}：文字の背景の色 " + "・".join(mc["background"]) + " は見ていません")
                if mc["lines"]:
                    notes.append(f"{where(l)}：下線・取り消し線の色 " + "・".join(mc["lines"]) + " は見ていません")
                for f2 in brandkit.markup_fonts(markup):
                    used_f.append(f2)
                    m = brandkit.judge_font("一部の文字の書体", f2, kit)
                    if m:
                        bad.append(f"{where(l)}：{m}")
            elif l.is_vector_layer():
                if l.get_enable_fill():
                    color("塗りの色", l, rgb8(l.get_fill_color()))
                if l.get_enable_stroke() and l.get_stroke_width() > 0:
                    color("線の色", l, rgb8(l.get_stroke_color()))
            elif not l.is_group() and not l.is_link_layer():
                raster += 1
            if brandkit.is_logo_name(l.get_name(), kit) and not l.is_group():
                link = None
                if l.is_link_layer():
                    gf = l.get_file()
                    link = gf.get_path() if gf and gf.get_path() else ""
                m = brandkit.judge_logo(link, folder, kit)
                if m:
                    bad.append(f"{where(l)}：{m}")
        missing = [f for f in kit["fonts"] if Gimp.Font.get_by_name(f) is None]
        lines = [f"ブランドキット「{kit['name']}」で {seen} 枚のレイヤーを確かめました。外れ {len(bad)} 件（目安です。合格の印ではありません）"]
        lines += bad
        if missing:
            lines.append("この GIMP に入っていないキットの書体：" + "・".join(missing) + "（書体のライセンスを確かめて入れてください）")
        lines += [f"見ていないもの：{t}" for t in notes]
        if raster:
            lines.append(f"見ていないもの：ふつうのレイヤー {raster} 枚の色（写真や、塗った色は見ていません。目で確かめてください）")
        lines += brandkit.unused(kit, used_c, used_f)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def pango_hex(value):
    """GIMP の文字が使う Pango と同じ読み方で、色の書き方（# の形・色の名前）を #RRGGBB にする。読めなければ None。透明さは捨てる。"""
    c = Pango.Color()
    ok = c.parse_with_alpha(value)
    ok = ok[0] if isinstance(ok, tuple) else ok
    return "#%02X%02X%02X" % (c.red >> 8, c.green >> 8, c.blue >> 8) if ok else None


def palette(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ブランドキットをパレットに登録", FIELDS_PALETTE, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        kit, _ = load(config)
        name = brandkit.palette_name(kit)
        if Gimp.Palette.get_by_name(name) is not None:
            raise ValueError(f"「{name}」というパレットが、もうあります。上書きも、別の名前での作り直しもしません"
                             "（パレットのダイアログで、前のものを消すか名前を変えてから、もう一度）")
        pal = Gimp.Palette.new(name)
        if pal is None or pal.get_name() != name:
            if pal is not None:
                pal.delete()
            raise ValueError("パレットを、ねらいの名前で作れませんでした")
        for c in kit["colors"]:
            pal.add_entry(c["name"], Gegl.Color.new(c["hex"]))
        lines = [f"パレット「{name}」を作り、{len(kit['colors'])} 色を入れました（GIMP の設定のフォルダの palettes に保存されます）"]
        lines += [f"  {c['name']}：{c['hex']}" for c in kit["colors"]]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class BrandKit(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_CHECK, PROC_PALETTE]

    def do_create_procedure(self, name):
        if name == PROC_CHECK:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, check, None)
            procedure.set_menu_label("ブランドキットで確かめる...")
            procedure.add_menu_path("<Image>/Image/GPM")          # 画像を見るツール。3-17 の入稿前チェックと同じ「画像」
            procedure.set_documentation("文字の色・書体、ベクターレイヤーの色、ロゴのリンクが、ブランドキットから外れていないかを出します",
                                        "画像は変えません。写真やふつうのレイヤーの色は見ません。", None)
        elif name == PROC_PALETTE:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, palette, None)
            procedure.set_menu_label("ブランドキットをパレットに登録...")
            procedure.add_menu_path("<Image>/File/GPM")           # GIMP の設定のフォルダにファイルを書くので「ファイル」
            procedure.set_documentation("ブランドキットの色を、GIMP のパレットにします", "同じ名前のパレットがあれば作りません。", None)
        else:
            return None
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("kit-file", "ブランドキットのファイル（JSON）", None,
                                    Gimp.FileChooserAction.OPEN, False, None, GObject.ParamFlags.READWRITE)
        if name == PROC_CHECK:
            scope = Gimp.Choice.new()
            scope.add("all", 0, "画像のレイヤー全部（グループの中もふくむ）", "")
            scope.add("selected", 1, "選んだレイヤーだけ", "")
            procedure.add_choice_argument("scope", "確かめる先", None, scope, "all", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(BrandKit.__gtype__, sys.argv)
