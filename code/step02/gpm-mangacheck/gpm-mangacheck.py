#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-14：漫画の原稿の 2 階調チェック（グレー・色が混ざっていないか）

すること
- 開いている原稿（見えている状態）の画素を全部調べ、白と黒のほかの画素（グレー・色）を数える
- 見つかったところに赤い枠を描いた「印の画像」を作る（元の画像は変えない）
- 入力のフォルダを選んだときは、その直下の原稿（PNG・TIFF・BMP）をまとめて調べ、
  保存先のフォルダに一覧（CSV）と、問題のあったページの印の画像（PNG）を書き出す

セキュリティと決まり
- 直さない。白か黒かに変えると線の太さやトーンが変わることがあるので、見せるだけにする（T17）
- 元のファイル・元の画像は変えない。入力と保存先は別のフォルダ。上書きしない（T04・T05）
- 1 ページが読めなくても、残りは続ける。一覧に理由を書く
- 一覧の CSV は、式として動かないようにする（report.safe_cell）
- 大きさと数に上限（1 ページ 1 億画素・一辺 30000px・1 回 300 ファイル）（T03）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import export, gimp_io, mangacheck, report

PLUG_IN_PROC = "plug-in-gpm-mangacheck"
PLUG_IN_BINARY = "gpm-mangacheck"
MARK = "#FF1744"
BAND = 256                 # 一度に読む行の数


def scan_image(img, tol):
    """見えている状態のコピーを作って、全部の画素を調べる。（コピー, Scan）を返す。"""
    dup = gimp_io.visible_copy(img, "jpeg")        # 透明は白にする（印刷では紙の白になるため）
    try:
        layer = dup.get_layers()[0]
        w, h = layer.get_width(), layer.get_height()
        s = mangacheck.Scan(w, h, tol)
        buf = layer.get_buffer()
        for y0 in range(0, h, BAND):
            rows = min(BAND, h - y0)
            s.add_rows(bytes(buf.get(Gegl.Rectangle.new(0, y0, w, rows), 1.0, "R'G'B' u8",
                                     Gegl.AbyssPolicy.NONE)), y0)
            gimp_io.progress(y0 + rows, h, "白と黒のほかの画素を探しています")
    except Exception:
        dup.delete()
        raise
    return dup, s


def add_marks(dup, s):
    """見つかったマスのまわりに、赤い枠を描いたレイヤーを足す。"""
    layer = dup.get_layers()[0]
    layer.set_name("原稿（コピー）")
    marks = Gimp.Layer.new(dup, "印（グレー・色のあるところ）", dup.get_width(), dup.get_height(),
                           Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    dup.insert_layer(marks, None, 0)
    marks.fill(Gimp.FillType.TRANSPARENT)
    runs = s.runs()
    if not runs:
        return
    Gimp.context_push()
    try:
        Gimp.context_set_antialias(False)
        for i, (x, y, w, h) in enumerate(runs):
            dup.select_rectangle(Gimp.ChannelOps.REPLACE if i == 0 else Gimp.ChannelOps.ADD, x, y, w, h)
        Gimp.Selection.grow(dup, 6)
        Gimp.Selection.border(dup, 3)
        Gimp.context_set_foreground(Gegl.Color.new(MARK))
        marks.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(dup)
    finally:
        Gimp.context_pop()


def check_one(img, tol):
    dup, s = scan_image(img, tol)
    try:
        add_marks(dup, s)
        ok, xres, yres = img.get_resolution()
    except Exception:
        dup.delete()
        raise
    return dup, s, mangacheck.dpi_note(xres if ok else None)


def check_folder(in_dir, out_dir, tol):
    src, dst = export.check_folders(in_dir, out_dir)
    files, skipped = export.list_images(src, max_files=mangacheck.MAX_FILES)
    keep = []
    for f in files:
        if f.suffix.lower() in mangacheck.SCAN_EXTS:
            keep.append(f)
        else:
            skipped.append((f.name, "JPEG などは、にじみでグレーが出ます。PNG か TIFF で書き出してから調べてください"))
    rows, saved, totals = [], [], {"白と黒だけ": 0, "問題あり": 0, "読めない": 0}
    for i, f in enumerate(keep):
        gimp_io.progress(i, len(keep), f"{i + 1}/{len(keep)}：{f.name}")
        try:
            img, _ = gimp_io.open_checked(f)
        except Exception as e:
            rows.append([f.name, "読めない", "", "", "", "", gimp_io.short_error(e), ""])
            totals["読めない"] += 1
            continue
        try:
            dup, s, note = check_one(img, tol)
            try:
                mark_name = ""
                if s.gray or s.color:
                    path = export.reserve_output(dst, export.output_name(f, "png", "-check"))
                    try:
                        dup.flatten()
                        gimp_io.export_image(dup, path, "png")
                    except Exception:
                        export.release_output(path)
                        raise
                    saved.append(path.name)
                    mark_name = path.name
                ok, xres, _ = img.get_resolution()
                rows.append([f.name, s.verdict(), s.gray, s.color, len(s.cells), f"{xres:.0f}" if ok else "",
                             note or "", mark_name])
                totals["問題あり" if (s.gray or s.color) else "白と黒だけ"] += 1
            finally:
                dup.delete()
        except Exception as e:
            rows.append([f.name, "読めない", "", "", "", "", gimp_io.short_error(e), ""])
            totals["読めない"] += 1
        finally:
            img.delete()
    for name, why in skipped:
        rows.append([name, "飛ばした", "", "", "", "", why, ""])
    path = export.reserve_output(dst, "manga-check.csv")
    try:
        report.write_report(path, mangacheck.REPORT_HEADER, rows)
    except Exception:
        export.release_output(path)
        raise
    return rows, saved, totals, path.name, len(skipped)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "漫画の原稿の 2 階調チェック",
                                   ["tolerance", "input-folder", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        tol = mangacheck.check_tol(config.get_property("tolerance"))
        in_dir = gimp_io.gfile_to_path(config.get_property("input-folder"))
        out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
        rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
        if in_dir is None:
            dup, s, note = check_one(image, tol)
            lines = ["2 階調チェック：" + mangacheck.describe(s)] + ([note] if note else [])
            lines.append("直していません。元の画像も変えていません")
            if run_mode == Gimp.RunMode.INTERACTIVE:
                Gimp.Display.new(dup)
            rv.insert(1, GObject.Value(Gimp.Image, dup))
            rv.insert(2, GObject.Value(GObject.TYPE_INT, s.gray))
            rv.insert(3, GObject.Value(GObject.TYPE_INT, s.color))
            rv.insert(4, GObject.Value(GObject.TYPE_STRV, lines))
            rv.insert(5, GObject.Value(GObject.TYPE_STRV, []))
        else:
            rows, saved, totals, csv_name, n_skip = check_folder(in_dir, out_dir, tol)
            lines = ["2 階調チェック（フォルダ）：" + "・".join(f"{k} {v}" for k, v in totals.items())
                     + f"・飛ばした {n_skip}", f"一覧：{csv_name}"]
            if saved:
                lines.append("印の画像：" + "、".join(saved))
            lines.append("直していません。元のファイルも変えていません")
            rv.insert(1, GObject.Value(Gimp.Image, None))
            rv.insert(2, GObject.Value(GObject.TYPE_INT, min(GLib.MAXINT32, sum(r[2] for r in rows if isinstance(r[2], int)))))
            rv.insert(3, GObject.Value(GObject.TYPE_INT, min(GLib.MAXINT32, sum(r[3] for r in rows if isinstance(r[3], int)))))
            rv.insert(4, GObject.Value(GObject.TYPE_STRV, lines))
            rv.insert(5, GObject.Value(GObject.TYPE_STRV, [csv_name] + saved))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    return rv


class MangaCheck(Gimp.PlugIn):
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
        procedure.set_menu_label("漫画の原稿の 2 階調チェック（グレー・色の混ざり）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("白と黒のほかの画素を探して、赤い枠で印をつけます",
                                    "直しません。入力のフォルダを選ぶと、まとめて調べて一覧（CSV）を書き出します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("tolerance", "ほぼ黒・ほぼ白とみなす幅（0〜32）", None, 0, mangacheck.MAX_TOL, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "まとめて調べるフォルダ（選ばなければ、開いている画像）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "一覧と印の画像を書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("marked", "印の画像（開いている画像を調べたとき）", None, True,
                                         GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("gray", "グレーの画素の数", None, 0, GLib.MAXINT32, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("color", "色の画素の数", None, 0, GLib.MAXINT32, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MangaCheck.__gtype__, sys.argv)
