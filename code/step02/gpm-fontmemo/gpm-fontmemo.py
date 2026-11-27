#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-26：フォントのライセンス確認メモ

すること
- 画像の文字レイヤー（見えないものも、マークアップで一部に使ったフォントも）のフォントを一覧にする
- フォントのフォルダを選ぶと、ファイルの中の名前の表で結びつけ、著作権・ライセンスの欄・fsType を「手がかり」として写す
- ライセンスを自分で書く欄をつけた CSV を、新しい名前で書く。前のメモを選ぶと、自分で書いた欄を引きつぐ

セキュリティと決まり
- ライセンスは判定しない（T16）。結果の最後に毎回そう書く
- 画像は変えない。メモは上書きしない（T05）。CSV のセルは safe_cell を通す
- フォントのファイルは GIMP に読みこませず、名前の表などを読むだけ（下のフォルダ・リンクは読まない。200 個・64MB まで）
- 前のメモは信用しない入力として、大きさ・行数・見出しを確かめる。UTF-8 で読めなければ Shift_JIS（cp932）で読む
- ネットにつながない（URL は写すだけで開かない）。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, fontmemo, gimp_io, text
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-fontmemo"
PLUG_IN_BINARY = "gpm-fontmemo"


def text_layers(image):
    out = []
    for layer, _ in gimp_io.walk_all_layers(image):
        if not layer.is_text_layer():
            continue
        markup = layer.get_markup() or ""
        body = layer.get_text() or text.strip_markup(markup)
        out.append((layer.get_name(), layer.get_font().get_name(), text.markup_fonts(markup) if markup else [],
                    body, gimp_io._is_shown(layer)))
    return out


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フォントのライセンス確認メモ",
                                   ["output-folder", "font-folder", "previous-memo"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    name = ""
    try:
        usage = fontmemo.collect(text_layers(image))
        if not usage:
            raise ValueError("文字レイヤーがありません（文字を画像にまとめたあとは、フォントは分かりません）")
        index, problems = None, []
        font_dir = gimp_io.gfile_to_path(g("font-folder"))
        if font_dir is not None:
            index, problems = fontmemo.scan_fonts(font_dir)
        prev, enc = {}, ""
        prev_path = gimp_io.gfile_to_path(g("previous-memo"))
        if prev_path is not None:
            prev, enc = fontmemo.read_previous_file(prev_path)
        rows = fontmemo.make_rows(usage, index, prev)
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        if out_dir is not None:
            out_dir = export.check_out_dir(out_dir)
            src = gimp_io.source_path(image)
            target = export.reserve_output(out_dir, fontmemo.memo_name(src.stem if src is not None else "image"))
            try:
                write_report(target, fontmemo.HEADER, rows)
            except Exception:
                export.release_output(target)
                raise
            name = target.name
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    lines = [f"フォントのライセンス確認メモ：フォント {len(rows)} 個。画像は変えていません"]
    for r in rows:
        lines.append(f"{r[0]}｜{r[1]}｜{r[3]}" + (f"｜{r[5]}｜{r[7]}" if r[5] else "")
                     + ("｜自分で書いた欄を引きつぎました" if any(r[8:]) else ""))
    lines += ["読めなかったフォント：" + p for p in problems]
    if enc:
        lines.append(f"前のメモを {enc} として読み、自分で書いた欄を {len(prev)} 個のフォントで引きつぎました。新しいメモは UTF-8（BOM つき）です")
    lines.append(f"{name} に書きました" if name else "書き出すフォルダを選んでいないので、一覧を出しただけです")
    lines.append(fontmemo.DISCLAIMER)
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, name))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, len(rows)))
    return rv


class FontMemo(Gimp.PlugIn):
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
        procedure.set_menu_label("フォントのライセンス確認メモ（CSV）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("画像で使っているフォントの一覧に、ライセンスを自分で書く欄をつけて CSV にします",
                                    "ライセンスは判定しません。画像は変えません。前のメモは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "メモを書くフォルダ（なければ一覧を出すだけ）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("font-folder", "フォントのファイルがあるフォルダ（なくてよい）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("previous-memo", "前のメモ（CSV。なくてよい）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("file", "書いたメモの名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "フォントの数", None, 0, 10000, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FontMemo.__gtype__, sys.argv)
