#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-18：srcset・picture の HTML を出す

すること
- 開いている画像（見えている状態）を、いくつかの幅（最初は 480・800・1200・1600・2400px）で書き出す
  元の画像より大きい幅は作らず、代わりに元の幅を入れる
- WebP と JPEG（picture）、JPEG だけ、WebP だけ から選ぶ
- srcset・sizes・width・height・alt（選べば loading="lazy"）を書いた HTML の断片を「名前-srcset.html」に書き出す

セキュリティと決まり
- 元の画像は変えない（T05）
- 書き出しは、選んだフォルダの直下だけ。どれか 1 つでも同じ名前があれば、全部に「-2」をつける。上書きしない（T04・T05）
- 途中で失敗したら、そのとき作ったファイルだけを消す
- alt と sizes は html.escape してから入れる。sizes と置き場所に使える文字を決める。ファイル名は %XX の形にして srcset に書く
- 書き出す画像には、撮影場所などのメタデータを入れない（T09）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, srcset

PLUG_IN_PROC = "plug-in-gpm-srcset"
PLUG_IN_BINARY = "gpm-srcset"


def write_all(image, out, files, page, sizes, quality, text, made):
    """made に、書いたファイルを順に足していく（失敗したとき、これだけを消す）。"""
    def reserve(name):
        p = out / name
        open(p, "xb").close()                        # 名前を決めたあとに誰かが作っていても、上書きしない
        made.append(p)
        return p
    heights = dict(sizes)
    dup = gimp_io.visible_copy(image, "jpeg")        # 見えている状態の、メタデータなしのコピー（透明は白）
    try:
        for i, (fmt, name, w) in enumerate(files):
            gimp_io.progress(i, len(files), f"書き出し {i + 1}/{len(files)}: {name}")
            one = dup.duplicate()
            try:
                gimp_io.scale_to(one, w, heights[w])
                gimp_io.export_image(one, reserve(name), fmt, quality)
            finally:
                one.delete()
    finally:
        dup.delete()
    with open(reserve(page), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "srcset・picture の HTML",
                                   ["format", "widths", "sizes", "alt", "lazy", "quality", "prefix",
                                    "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        fmts = srcset.check_choice(g("format"))
        sizes, skipped = srcset.plan(srcset.parse_widths(g("widths")), image.get_width(), image.get_height())
        attr = srcset.check_sizes(g("sizes"))
        alt = srcset.check_alt(g("alt"))
        prefix = srcset.check_prefix(g("prefix"))
        out = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        src = gimp_io.source_path(image)
        existing = [p.name for p in out.iterdir()]
        files, page = srcset.file_names(src.stem if src else "image", sizes, fmts, existing)
        text = srcset.snippet(prefix, files, fmts, sizes[-1], attr, alt, g("lazy"))
    except Exception as ex:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    made = []
    try:
        write_all(image, out, files, page, sizes, g("quality"), text, made)
    except Exception as ex:
        for p in reversed(made):
            try:
                p.unlink()
            except OSError:
                pass
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    found = srcset.notes(skipped, image.get_width(), alt)
    lines = [srcset.describe(sizes, fmts) + "。元の画像は変えていません",
             f"書き出し（メタデータなし）：{len(made) - 1} 枚と {page}"]
    if g("lazy"):
        lines.append('loading="lazy" をつけました。ページの下のほうの画像だけに使ってください（開いてすぐ見える画像には使わない）')
    else:
        lines.append('loading="lazy" はつけていません（最初の値）。ページの下のほうの画像なら、つけてもかまいません')
    lines += found
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, [p.name for p in made]))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, text.splitlines()))
    return rv


class Srcset(Gimp.PlugIn):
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
        procedure.set_menu_label("srcset・picture の HTML を書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("いくつかの幅の画像と、srcset・picture の HTML を書き出します",
                                    "元の画像より大きい幅は作りません。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        fmt = Gimp.Choice.new()
        fmt.add("both", 0, "WebP と JPEG（picture）", "")
        fmt.add("jpeg", 1, "JPEG だけ（img）", "")
        fmt.add("webp", 2, "WebP だけ（img）", "")
        procedure.add_choice_argument("format", "形式", None, fmt, "both", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("widths", "幅（px。「,」で区切る）", None, srcset.DEFAULT_WIDTHS,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("sizes", "sizes（表示する幅。例：100vw）", None, "100vw",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("alt", "alt（何が写っているか）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("lazy", "loading=\"lazy\" をつける（ページの下のほうの画像だけ）", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（1〜100）", None, 1, 100, 82, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("prefix", "置き場所（空ならファイル名だけ。例：/images/）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("notes", "知らせ", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("html", "HTML の断片", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Srcset.__gtype__, sys.argv)
