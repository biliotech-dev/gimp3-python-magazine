#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-62：Excel の台帳と、商品の画像のフォルダを突き合わせる

すること
- 台帳（.xlsx か .csv）の「商品コード」の列と、画像のフォルダのファイル名をくらべ、
  欠け（台帳にあって画像がない）・余り（画像があって台帳にない）・台帳の重複を出す
- 画像の先頭を読んで幅と高さを見て、短い辺が決めた画素より小さい画像も出す（画像は開かない）
- 最初は「見るだけ」。「報告の CSV を書き出す」にすると、保存先のフォルダの直下に ledger-check.csv を書く（上書きしない）

セキュリティと決まり
- openpyxl などの外のライブラリは入れない。.xlsx は zipfile と xml.etree で文字と数字だけ読む（T02）
- 台帳は 5MB・展開して 50MB・圧縮率 100 倍まで。DOCTYPE のある XML は読まない。行 20,000・画像 20,000 枚まで（T03）
- 画像のファイルは動かさない・名前を変えない・消さない。台帳も変えない（T05）
- 報告の CSV は、= + - @ で始まる値の頭に ' をつける。ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, ledger as L
from gpm_core.imageinfo import read_image_info
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-ledger"
PLUG_IN_BINARY = "gpm-ledger"
FIELDS = ["ledger-file", "column", "image-folder", "min-side", "output-folder", "mode"]


def sizes_of(folder, files, min_side):
    """画像の先頭だけ読んで、小さい・読めないものを集める。"""
    out = {}
    for f in files:
        try:
            info = read_image_info(folder / f)
        except Exception:
            out[f] = "読めない（画像の形ではないか、こわれている）"
            continue
        why = L.check_size(info.width, info.height, min_side)
        if why:
            out[f] = why
    return out


def make(ledger_path, column, image_dir, min_side, out_dir, mode):
    if mode not in L.MODES:
        raise L.LedgerError("することの選び方がちがいます")
    if ledger_path is None:
        raise L.LedgerError("台帳のファイルを選んでください")
    if image_dir is None or not image_dir.is_dir():
        raise L.LedgerError("画像のフォルダを選んでください")
    rows = L.read_ledger(ledger_path)
    codes, bad = L.codes_from(rows, column)
    files = L.list_images(image_dir)
    res = L.match(codes, files, bad=bad)
    sizes = sizes_of(image_dir, files, min_side)
    out = L.describe(res, len(files), sizes)
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise L.LedgerError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    text = L.report_csv(L.report_rows(res, sizes))
    target = export.reserve_output(dst, L.REPORT)
    try:
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except Exception:
        export.release_output(target)
        raise
    return [target], out + [f"→ {target.name}"]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "台帳と画像の突き合わせ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(gimp_io.gfile_to_path(g("ledger-file")), g("column"), gimp_io.gfile_to_path(g("image-folder")),
                            g("min-side"), gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Ledger(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("Excel の台帳と画像を突き合わせる...")
        procedure.add_menu_path("<Image>/File/GPM")              # 報告のファイルを書き出すので「ファイル」
        procedure.set_documentation("台帳の商品コードと画像のファイル名をくらべて、欠け・余り・重複・小さい画像を出します",
                                    "画像も台帳も変えません。最初は見るだけです。報告は上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("ledger-file", "台帳のファイル（.xlsx か .csv）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_string_argument("column", "商品コードの列の見出し", None, "商品コード", rw)
        procedure.add_file_argument("image-folder", "画像のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_int_argument("min-side", "画像の短い辺の下限（0 なら見ない）", None, 0, 10000, 800, rw)
        procedure.add_file_argument("output-folder", "報告の保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(L.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 1, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Ledger.__gtype__, sys.argv)
