#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-10：プロフィールの格子投稿（1枚の絵を 3 列に分けて、投稿する順に書き出す）

すること
- 開いている画像（見えている状態）を、全体の比率に合わせて切り抜く（または余白をつける）
- 決めた大きさに縮めて、マスごとに書き出す
- ファイル名に投稿の順番を入れる。右下のマスが 01、左上のマスが最後
- 順番の一覧（CSV）も保存する

セキュリティの方針
- マスの大きさ・行と列の数・すきまは、決まった選択肢か、JSON のレシピだけで決める（T07）
- 全体の大きさに上限がある。大きすぎる画像は作らない（T03）
- 開いている画像は変えない。保存先の直下にだけ書き、上書きしない（T04・T05）
- 向きの情報は先に画素に反映してから、メタデータを消して書き出す（T09）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, sns
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-grid-split"
PLUG_IN_BINARY = "gpm-grid-split"
REPORT_NAME = "gpm-grid-split-report.csv"


def choose_grid(grid, recipe_path, rows):
    if grid == "recipe":
        if recipe_path is None:
            raise ValueError("「レシピで決める」のときは、レシピのファイルを選んでください")
        return sns.load_grid_recipe_file(recipe_path)     # 行の数もレシピに従う
    return sns.with_rows(sns.BUILTIN_GRIDS[grid], rows)


def make_sheet(image, spec, fit, fmt):
    """見えている状態を、全体の大きさ（sheet）にした「コピー」を作る。"""
    sw, sh = sns.sheet_size(spec)
    first = image.duplicate()
    try:
        rotated = gimp_io.apply_orientation(first)     # 消す前に、向きを画素に反映
        base = gimp_io.visible_copy(first, fmt)          # ここでメタデータも消える
    finally:
        first.delete()
    try:
        w, h = base.get_width(), base.get_height()
        if fit == "crop":
            x, y, cw, ch = sns.crop_box(w, h, sw, sh)
            if (cw, ch) != (w, h):
                base.crop(cw, ch, x, y)
            gimp_io.scale_to(base, sw, sh)
            upscaled = cw < sw
        else:
            k = min(sw / w, sh / h)
            nw, nh = max(1, min(sw, round(w * k))), max(1, min(sh, round(h * k)))
            gimp_io.scale_to(base, nw, nh)
            gimp_io.pad_to(base, sw, sh, "#FFFFFF")
            upscaled = k > 1
    except Exception:
        base.delete()
        raise
    return base, rotated, upscaled


def split(image, out_dir, spec, fit, fmt, quality):
    out_dir = export.check_out_dir(out_dir)
    src = gimp_io.source_path(image) or Path("untitled")
    sheet, rotated, upscaled = make_sheet(image, spec, fit, fmt)
    rows = []
    tw, th = spec.tile
    try:
        cells = sns.tiles(spec)
        for i, (no, r, c, x, y) in enumerate(cells):
            gimp_io.progress(i, len(cells), f"書き出し {i + 1}/{len(cells)}")
            copy = sheet.duplicate()
            try:
                copy.crop(tw, th, x, y)
                out = export.reserve_output(out_dir, export.output_name(src, fmt, f"_post-{no:02d}_r{r}c{c}"))
                try:
                    gimp_io.export_image(copy, out, fmt, quality)
                except Exception:
                    export.release_output(out)
                    raise
            finally:
                copy.delete()
            rows.append([no, f"{r} 行目・{c} 列目", out.name, f"{tw}x{th}"])
        gimp_io.progress(len(cells), len(cells), "書き出し 完了")
    finally:
        sheet.delete()
    notes = []
    if rotated:
        notes.append(["", "（メモ）", "向きの情報どおりに回してから分けました", ""])
    if upscaled:
        notes.append(["", "（メモ）", "元の画像が小さいので、拡大しています。ぼやけることがあります", ""])
    report = export.reserve_output(out_dir, REPORT_NAME)
    write_report(report, ["投稿の順番", "プロフィールでの場所", "ファイル", "大きさ"], rows + notes)
    return len(rows), report


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "格子投稿に分ける",
                                   ["output-folder", "grid", "rows", "recipe-file", "fit",
                                    "format", "quality"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        spec = choose_grid(config.get_property("grid"),
                           gimp_io.gfile_to_path(config.get_property("recipe-file")),
                           config.get_property("rows"))
        n, report = split(image, gimp_io.gfile_to_path(config.get_property("output-folder")),
                          spec, config.get_property("fit"), config.get_property("format"),
                          config.get_property("quality"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"格子投稿：{n} 枚を書き出しました。01 から順に投稿します。一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class GridSplit(Gimp.PlugIn):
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
        procedure.set_menu_label("格子投稿に分ける...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("1枚の絵を、プロフィールの格子に並ぶように分けて書き出します",
                                    "ファイル名の番号の順に投稿すると、プロフィールで1枚の絵に並びます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        grid = Gimp.Choice.new()
        for i, (key, spec) in enumerate(sns.BUILTIN_GRIDS.items()):
            grid.add(key, i, spec.label, "")
        grid.add("recipe", len(sns.BUILTIN_GRIDS), "レシピで決める（JSON）",
                 "マスの大きさ・列・行・すきまを自分で決めます")
        procedure.add_choice_argument("grid", "マスの形", None, grid, "3x4",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("rows", "行の数（レシピのときは使わない）", None, 1, 4, 3,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("recipe-file", "レシピのファイル（JSON）", None,
                                    Gimp.FileChooserAction.OPEN, True, None,
                                    GObject.ParamFlags.READWRITE)
        fit = Gimp.Choice.new()
        fit.add("crop", 0, "比率に合わせて真ん中を切り抜く", "")
        fit.add("pad", 1, "全部入れて、白い余白をつける", "")
        procedure.add_choice_argument("fit", "比率が違うとき", None, fit, "crop",
                                      GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("jpeg", 0, "JPEG", "")
        fmt.add("png", 1, "PNG", "")
        procedure.add_choice_argument("format", "形式", None, fmt, "jpeg",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "JPEG の画質", None, 1, 100, 90,
                                   GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(GridSplit.__gtype__, sys.argv)
