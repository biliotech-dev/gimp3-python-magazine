#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-22：測定ログ（パスで引いた線と選択範囲を測って、CSV に残す）

すること
- 画像のすべてのパス（または、パスのパネルで選んでいるパスだけ）の、線（ストローク）ごとに測る
  - 始点と終点（最初と最後の点）、その直線の距離、パスに沿った線の長さ、角度
  - 角度は、右向き 0 度、画面の上へ回る向きが＋（-180〜180 度）
- 選択範囲があれば、その外枠の位置・幅・高さも測る
- 解像度（dpi）から mm も出す
- 保存先のフォルダに「測定ログ-（画像の名前）.csv」を新しく作って書く。
  同じ名前があれば「(2)」をつける（前のログを上書きしない。追記もしない）

セキュリティと決まり
- 画像は変えない（読むだけ）
- CSV のセルが = + - @ で始まるときは ' をつけ、表計算ソフトで式として動かないようにする（report.safe_cell）。
  ただし -26.57 のような、ただの数はそのまま（数として並べ替えられるように）
- 保存先はフォルダの直下だけ（safe_join）。リンクのフォルダは使わない
- 1回に書くのは 1000 行まで
- ログに書くのは、パスの名前と数字だけ（画像の中身やファイルの場所は書かない）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, measure, report

PLUG_IN_PROC = "plug-in-gpm-measure-log"
PLUG_IN_BINARY = "gpm-measure-log"


def collect(img, which):
    ok, xres, _ = img.get_resolution()
    dpi = measure.check_dpi(xres)
    paths = img.get_selected_paths() if which == "selected" else img.get_paths()
    rows = []
    for path in paths:
        for i, sid in enumerate(path.get_strokes(), 1):
            _, points, _ = path.stroke_get_points(sid)
            if len(points) < 12:                     # 点が1つだけの線は測らない
                continue
            length = path.stroke_get_length(sid, 0.1)
            rows.append(measure.stroke_row(path.get_name(), i, points, length, dpi))
            if len(rows) > measure.MAX_ROWS:
                raise ValueError(f"測るものが多すぎます（{measure.MAX_ROWS} 行まで）")
    _, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    if non_empty and not Gimp.Selection.is_empty(img):
        rows.append(measure.selection_row(x1, y1, x2, y2, dpi))
    return rows


def image_label(img):
    f = img.get_file()
    return f.get_basename() if f is not None else (img.get_name() or "")


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "測定ログ", ["paths", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    out = None
    try:
        out_dir = export.check_out_dir(gimp_io.gfile_to_path(config.get_property("output-folder")))
        rows = collect(image, config.get_property("paths"))
        if not rows:
            raise ValueError("測るものがありません。パスで線を引くか、選択範囲を作ってください")
        out = export.reserve_output(out_dir, measure.log_name(image_label(image)))
        report.write_report(out, measure.HEADER, rows)
    except Exception as e:
        if out is not None:
            export.release_output(out)
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"{len(rows)} 行を {out.name} に書きました")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, str(out)))
    return rv


class MeasureLog(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE
                                       | Gimp.ProcedureSensitivityMask.DRAWABLES
                                       | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("測定ログ...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("パスで引いた線と選択範囲を測って、CSV に残します",
                                    "長さ・角度・mm を、保存先のフォルダに新しい CSV として書きます。画像は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        which = Gimp.Choice.new()
        which.add("all", 0, "すべてのパス", "")
        which.add("selected", 1, "選んでいるパスだけ", "")
        procedure.add_choice_argument("paths", "測るパス", None, which, "all", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    False, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("csv", "CSV", "書いた CSV の場所", "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MeasureLog.__gtype__, sys.argv)
