#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-11：フォントの一括変更と、文字の置き換え（開いている画像の文字レイヤー）

すること
- 「調べる」：文字レイヤーごとに、フォント・一部に使われているフォント・文字の見本を一覧（CSV）にする
- 「置き換える」：決めたフォントを別のフォントに変え、決めた文字を別の文字に置き換える
  （元に戻すの1回分にまとめる）

セキュリティの方針
- 置き換えは「書いたとおりの文字」だけ。正規表現も eval も使わない（T07）
- 文字・フォントの名前に、制御文字や見えない書式文字（向きを変える文字など）は使えない
- 一部だけフォントを変えた文字（マークアップ）は、タグの外の文字と font の値だけを書き換える。
  XML として読まない。書き戻す文字は、< > & をエスケープする
- 後のフォントは、GIMP に入っているものだけ。フォントのファイルは読み込まない
- 一覧の CSV は、保存先の直下に上書きせずに書く（T04・T05）。セルは safe_cell を通す
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, text
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-text-replace"
PLUG_IN_BINARY = "gpm-text-replace"
REPORT_NAME = "gpm-text-replace-report.csv"
MAX_LAYERS = 500


def find_font(name):
    """GIMP に入っているフォントを、名前で探す。なければ、似た名前を5つまで添えて断る。"""
    font = Gimp.Font.get_by_name(name)
    if font is not None:
        return font
    low = name.lower()
    near = [f.get_name() for f in Gimp.fonts_get_list("") if low in f.get_name().lower()][:5]
    hint = f"。似た名前：{'、'.join(near)}" if near else ""
    raise ValueError(f"フォント「{name}」は入っていません（太さまで含めた名前で書きます{hint}）")


def text_layers(image, visible_only):
    out = [(l, shown) for l, shown in gimp_io.walk_all_layers(image)
           if l.is_text_layer() and (shown or not visible_only)]
    if len(out) > MAX_LAYERS:
        raise ValueError(f"文字レイヤーは {MAX_LAYERS} 枚までです（{len(out)} 枚あります）")
    return out


def layer_text(layer):
    markup = layer.get_markup()
    if markup:
        return "マークアップ", markup, text.strip_markup(markup)
    return "ふつう", None, layer.get_text() or ""


def survey(image, out_dir, visible_only):
    out_dir = export.check_out_dir(out_dir)
    rows = []
    for layer, shown in text_layers(image, visible_only):
        kind, markup, plain = layer_text(layer)
        base = layer.get_font().get_name()
        parts = text.markup_fonts(markup) if markup else []
        installed = "あり" if Gimp.Font.get_by_name(base) is not None else "見つからない"
        size, _unit = layer.get_font_size()
        rows.append([layer.get_name(), "見える" if shown else "隠れている", kind, base, installed,
                     "・".join(parts), round(size, 1), text.preview(plain)])
    report = export.reserve_output(out_dir, REPORT_NAME)
    write_report(report, ["レイヤー", "表示", "種類", "フォント", "GIMP に", "一部に使われているフォント",
                          "大きさ", "文字の見本"], rows)
    return len(rows), report


def replace(image, rule, visible_only, out_dir):
    if out_dir is not None:
        out_dir = export.check_out_dir(out_dir)
    fonts = {name: find_font(name) for name in set(rule.font_map.values())}   # 先に全部確かめる
    targets = text_layers(image, visible_only)
    rows, changed = [], 0
    image.undo_group_start()
    try:
        for layer, _shown in targets:
            name = layer.get_name()
            if layer.get_lock_content():
                rows.append([name, "", "", "", 0, "飛ばした", "中身に鍵がかかっています", ""])
                continue
            kind, markup, plain = layer_text(layer)
            before = layer.get_font().get_name()
            to = text.target_font(rule, before)
            try:
                if markup:
                    new_markup, n_text, n_font = text.replace_markup(markup, rule)
                    new_plain = text.strip_markup(new_markup)
                else:
                    new_plain, n_text = text.replace_plain(plain, rule.pairs, rule.match_case)
                    n_font = 0
                did = False
                if to is not None and to != before:
                    layer.set_font(fonts[to])
                    did = True
                if markup and (n_text or n_font):
                    if not layer.set_markup(new_markup):
                        raise ValueError("GIMP がマークアップを受け付けませんでした")
                    did = True
                elif not markup and n_text:
                    layer.set_text(new_plain)
                    did = True
                left = [f for f in text.markup_fonts(layer.get_markup() or "") if f not in fonts]
                note = f"一部に別のフォントが残っています：{'・'.join(left)}" if left else ""
                after = layer.get_font().get_name()
                rows.append([name, kind, before, after, n_text, "変えた" if did else "そのまま", note,
                             f"{text.preview(plain, 20)} → {text.preview(new_plain, 20)}" if n_text else ""])
                changed += did
            except Exception as e:  # 1枚の失敗で全体を止めない
                rows.append([name, kind, before, "", 0, "NG", gimp_io.short_error(e), ""])
    finally:
        image.undo_group_end()
    report = None
    if out_dir is not None:
        report = export.reserve_output(out_dir, REPORT_NAME)
        write_report(report, ["レイヤー", "種類", "前のフォント", "後のフォント", "置き換えた文字の数",
                              "結果", "メモ", "文字（前 → 後）"], rows)
    return changed, len(targets), rows, report


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フォントと文字の置き換え",
                                   ["mode", "font-from", "font-to", "find", "replace-with",
                                    "match-case", "recipe-file", "visible-only", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        visible_only = config.get_property("visible-only")
        if config.get_property("mode") == "survey":
            n, report = survey(image, out_dir, visible_only)
            msg = f"文字の置き換え：文字レイヤー {n} 枚を調べました。一覧：{report.name}"
        else:
            recipe = gimp_io.gfile_to_path(config.get_property("recipe-file"))
            fields = [config.get_property(k) for k in ("font-from", "font-to", "find", "replace-with")]
            if recipe is not None:
                if any(fields):
                    raise ValueError("レシピと、画面の入力は、どちらか片方だけにしてください")
                rule = text.load_recipe_file(recipe)
            else:
                rule = text.make_rule(*fields, config.get_property("match-case"))
            changed, n, _rows, report = replace(image, rule, visible_only, out_dir)
            msg = f"文字の置き換え：{n} 枚中 {changed} 枚を変えました" + (f"。一覧：{report.name}" if report else "")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(msg)
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class TextReplace(Gimp.PlugIn):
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
        procedure.set_menu_label("フォントと文字の置き換え...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("文字レイヤーのフォントを一括で変え、文字を置き換えます",
                                    "置き換えは、書いたとおりの文字だけです。正規表現は使いません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        mode = Gimp.Choice.new()
        mode.add("survey", 0, "調べる（一覧を保存するだけ）", "")
        mode.add("replace", 1, "置き換える", "")
        procedure.add_choice_argument("mode", "すること", None, mode, "survey",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font-from", "前のフォント（空ならすべての文字レイヤー）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font-to", "後のフォント（空ならフォントは変えない）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("find", "探す文字", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("replace-with", "置き換える文字", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("match-case", "大文字と小文字を区別する", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("recipe-file", "レシピのファイル（JSON・いくつもの組をまとめて）", None,
                                    Gimp.FileChooserAction.OPEN, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("visible-only", "見えている文字レイヤーだけ", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "一覧の保存先（調べるときは必要）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(TextReplace.__gtype__, sys.argv)
