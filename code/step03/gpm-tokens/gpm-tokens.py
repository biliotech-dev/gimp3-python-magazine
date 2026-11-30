#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-41：デザイントークン（色・文字の大きさ）を書き出す（Figma の変数の書き出しの代わり）

すること
- 選んだパレットの色と、画像の中の文字レイヤーの大きさ（px）を、デザイントークンにする
  パレットを選ばないときは、文字レイヤーの色を使う
- 書き出す形：CSS の変数（:root）・デザイントークンの JSON（DTCG 2025.10）・Tailwind CSS v4 の @theme
- 既定は「書き出さずに、一覧を見るだけ」。オフにすると、選んだフォルダに上書きせずに書く

決まり
- AI ではない。ネット・外部コマンド・外部ライブラリは使わない。画像もパレットも変えない
- トークンの名前は英小文字・数字・「-」だけ。レイヤーやパレットの名前は、そのまま書かない（core.tokens）
- JavaScript の設定ファイルは書かない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Babl', '0.1')
from gi.repository import Babl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, safety, textstyle, tokens

PROC = "plug-in-gpm-tokens"
PLUG_IN_BINARY = "gpm-tokens"
FIELDS = ["palette", "format", "preview", "output-folder"]
MAX_LAYERS = 500


def walk(layers):
    for l in layers:
        yield l
        if l.is_group():
            yield from walk(l.get_children())


def hex8(color):
    """Gegl の色 → "#rrggbb"（sRGB）。get_rgba はリニアの小数なので、形式を決めて読む。"""
    b = bytes(color.get_bytes(Babl.format("R'G'B'A u8")).get_data())
    return "#%02x%02x%02x" % (b[0], b[1], b[2])


def palette_colors(name):
    pal = Gimp.Palette.get_by_name(name)
    if pal is None:
        raise ValueError(f"パレット「{safety.clean_text(name)[:60]}」がありません（パレットのダイアログに出る名前で書いてください）")
    cols = pal.get_colors()
    if len(cols) > tokens.MAX_TOKENS:
        raise ValueError(f"パレットの色が多すぎます（{len(cols)} 色。{tokens.MAX_TOKENS} 色まで）")
    return [(pal.get_entry_name(i)[1] or "", hex8(c)) for i, c in enumerate(cols)]


def text_layers(image):
    out = []
    for l in walk(image.get_layers()):
        if l.is_text_layer():
            out.append(l)
            if len(out) > MAX_LAYERS:
                raise ValueError(f"文字レイヤーが多すぎます（{MAX_LAYERS} 枚まで）")
    return sorted(out, key=lambda l: (l.get_offsets()[2], l.get_offsets()[1]))      # 画像の上から順に（見出し・本文…）


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "デザイントークンを書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        fmt = g("format")
        preview = g("preview")
        out_dir = None if preview else export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        texts = text_layers(image)
        _ok, _xres, yres = image.get_resolution()
        sizes, warns = [], []
        for l in texts:
            size, unit = l.get_font_size()
            px = textstyle.to_px(size, unit.get_factor(), yres)                              # pt などは解像度で px に直す
            sizes.append((l.get_name(), px))
            parts = tokens.markup_sizes(l.get_markup())
            if parts:
                warns.append(f"注意：文字レイヤー「{safety.clean_text(l.get_name())[:40]}」は、一部だけ大きさが違います"
                             f"（マークアップの {'・'.join(parts)}）。トークンにしたのは、レイヤーの大きさ {tokens._num(px)}px だけです")
        pname = (g("palette") or "").strip()
        if pname:
            colors, from_what = palette_colors(pname), f"パレット「{safety.clean_text(pname)[:60]}」の色"
        else:
            colors, from_what = [(l.get_name(), hex8(l.get_color())) for l in texts], "文字レイヤーの色"
        toks, notes = tokens.build(colors, sizes)
        body = tokens.render(toks, fmt)
        f = image.get_file()
        stem = Path(f.get_path()).stem if f is not None and f.get_path() else Path(image.get_name()).stem
        n_c = sum(t.kind == "color" for t in toks)
        head = f"{tokens.FORMAT_TEXT[fmt]}：色 {n_c} 個（{from_what}）・文字の大きさ {len(toks) - n_c} 個（文字レイヤー {len(texts)} 枚から）"
        if preview:
            lines = ["まだ書き出していません（「見るだけ」をオフにすると、選んだフォルダに上書きせずに書きます）", head]
        else:
            out = tokens.write_new(out_dir, stem, fmt, body)     # 作った記述子にそのまま書く（名前で開き直さない）
            lines = [f"書き出しました：{out.name}（{len(body.encode('utf-8')):,} バイト。画像とパレットは変えていません）", head]
        lines += tokens.listing(toks, fmt) + [f"外したもの：{t}" for t in notes] + warns
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:200]))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Tokens(Gimp.PlugIn):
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
        procedure.set_menu_label("デザイントークンを書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")        # ファイルを書くツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("パレットの色と文字レイヤーの大きさを、CSS の変数・トークンの JSON・Tailwind の @theme にします",
                                    "既定は見るだけ。書き出すときは、選んだフォルダに上書きせずに書きます。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("palette", "パレットの名前（空なら文字レイヤーの色）", None, "", GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("css", 0, "CSS の変数（:root）", "--color-…・--font-size-…")
        fmt.add("json", 1, "トークンの JSON（DTCG 2025.10）", "名前.tokens.json")
        fmt.add("tailwind", 2, "Tailwind CSS v4 の @theme", "--color-…・--text-…")
        procedure.add_choice_argument("format", "書き出す形", None, fmt, "css", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "書き出さずに、一覧を見るだけ", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出す先のフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    False, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Tokens.__gtype__, sys.argv)
