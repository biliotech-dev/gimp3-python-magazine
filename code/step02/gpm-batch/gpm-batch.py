#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-3：一括処理（フォルダの画像に、決めた手順を順にあてる）

すること
- 「一括レシピ」（JSON）に書いた手順を、フォルダの画像に順にあてて、別のフォルダに書き出す
  手順：縮める・調整（明るさなど）・白黒・枠・背景を塗る（10 個まで）
- サブフォルダにも入れる（3 階層まで）。保存先には、入力と同じフォルダの形を作る
- 試し運転（最初の値）：ファイルを開かず、先頭だけを読んで、できあがりの名前と大きさの一覧を返す。何も書かない
  （JPEG の「向き」の情報も読み、回したあとの縦横で計算する）
- 本番：書き出したあと、結果の一覧（CSV）を保存先に残す

セキュリティと決まり
- 元の画像は変えない。保存先が入力の中、入力が保存先の中、のどちらも断る（T05）
- リンクは、ファイルもフォルダも飛ばす。保存先のフォルダの外には書かない。上書きしない（T04・T05）
- レシピは JSON だけ。知らない項目・範囲外の値・2 回書きは断る。eval しない（T07）
- 開く前に大きさを確かめる。1 回 500 ファイルまで（T03）
- メタデータは書き出さない（T09）。一覧（CSV）は式として動かないようにする
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import adjust, batch, export, gimp_io, layout, safety
from gpm_core.imageinfo import oriented_size, read_image_info, read_orientation
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-batch"
PLUG_IN_BINARY = "gpm-batch"
REPORT_NAME = "gpm-batch-report.csv"
HEADER = ["元のファイル", "結果", "保存したファイル／理由", "元の大きさ", "新しい大きさ"]


def out_folder(dst, rel):
    """保存先の中に、入力と同じ形のフォルダを作る。リンクになっているフォルダは使わない。"""
    cur = dst
    for part in batch.out_parts(rel):
        cur = cur / part
        if cur.is_symlink() or (cur.exists() and not cur.is_dir()):
            raise safety.UnsafePathError(f"保存先の「{part}」がリンクかファイルなので、使いません")
        cur.mkdir(exist_ok=True)
    return safety.safe_join(dst, *batch.out_parts(rel))


def apply_step(img, step):
    layer = img.get_layers()[0]
    if step["do"] == "resize":
        w, h = layout.fit_long_edge(img.get_width(), img.get_height(), step["long_edge"], step["allow_upscale"])
        gimp_io.scale_to(img, w, h)
    elif step["do"] == "adjust":
        op, params = adjust.preset_params(step["kind"], step["strength"])
        f = Gimp.DrawableFilter.new(layer, op, adjust.adjust_name(step["kind"], step["strength"]))
        cfg = f.get_config()
        for key, value in params:
            cfg.set_property(key, value)
        layer.merge_filter(f)
    elif step["do"] == "grayscale":
        f = Gimp.DrawableFilter.new(layer, "gimp:desaturate", "白黒")   # 古い desaturate は 3.2 で非推奨
        f.get_config().set_property("mode", Gimp.DesaturateMode.LUMINANCE)
        layer.merge_filter(f)
    elif step["do"] == "border":
        gimp_io.pad_to(img, img.get_width() + 2 * step["px"], img.get_height() + 2 * step["px"], step["color"])
    else:
        gimp_io.flatten_onto(img, step["color"])


def run_batch(src_dir, dst_dir, recipe_file, subfolders, dry_run):
    if recipe_file is None:
        raise ValueError("一括レシピ（JSON）のファイルを選んでください")
    recipe = batch.load_batch_file(recipe_file)
    src, dst = batch.check_folders(src_dir, dst_dir)
    files, skipped = batch.walk_images(src, subfolders)
    fmt, quality, suffix = recipe["output"]["format"], recipe["output"]["quality"], recipe["output"]["suffix"]
    steps = recipe["steps"]
    rows, plan = [], []
    for i, rel in enumerate(files):
        gimp_io.progress(i, len(files), f"{'試し運転' if dry_run else '処理'} {i + 1}/{len(files)}: {rel.name}")
        name = export.output_name(rel, fmt, suffix)
        out_rel = "/".join(batch.out_parts(rel) + [name])
        try:
            if dry_run:
                info = read_image_info(src / rel)
                safety.check_image_size(info.width, info.height)
                w0, h0 = oriented_size(info.width, info.height, read_orientation(src / rel))  # 本番と同じく、回してから
                w, h = batch.planned_size(w0, h0, steps)
                rows.append([rel.as_posix(), "試し運転", out_rel, f"{w0}x{h0}", f"{w}x{h}"])
                plan.append(f"{rel.as_posix()} → {out_rel}（{w0}x{h0} → {w}x{h}）")
                continue
            img, info = gimp_io.open_checked(src / rel)
            try:
                if info.format == "gif" and len(img.get_layers()) > 1:
                    raise ValueError("アニメーションGIFは対象外です（1枚目だけになるのを防ぐため）")
                gimp_io.apply_orientation(img)
                gimp_io.to_rgb(img)
                gimp_io.merge_layers(img)
                before = f"{img.get_width()}x{img.get_height()}"
                for step in steps:
                    apply_step(img, step)
                if fmt == "jpeg":
                    gimp_io.flatten_onto(img, "#FFFFFF")      # JPEG は透明を持てないので白にする
                gimp_io.strip_metadata(img)
                out = export.reserve_output(out_folder(dst, rel), name)
                try:
                    gimp_io.export_image(img, out, fmt, quality)
                except Exception:
                    export.release_output(out)
                    raise
                saved = out.relative_to(dst).as_posix()
                rows.append([rel.as_posix(), "OK", saved, before, f"{img.get_width()}x{img.get_height()}"])
                plan.append(f"{rel.as_posix()} → {saved}")
            finally:
                img.delete()
        except Exception as e:  # 1枚の失敗で全体を止めない
            rows.append([rel.as_posix(), "NG", gimp_io.short_error(e), "", ""])
            plan.append(f"{rel.as_posix()} → NG：{gimp_io.short_error(e)}")
    gimp_io.progress(len(files), len(files), "完了")
    rows += [[r, "飛ばした", reason, "", ""] for r, reason in skipped]
    report = None
    if not dry_run:
        report = export.reserve_output(dst, REPORT_NAME)
        write_report(report, HEADER, rows)
    ok = sum(1 for r in rows if r[1] in ("OK", "試し運転"))
    return ok, len(rows) - ok, plan, report, batch.describe(steps)


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "一括処理",
                                   ["input-folder", "output-folder", "recipe-file", "subfolders", "dry-run"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    dry = config.get_property("dry-run")
    try:
        ok, ng, plan, report, steps_text = run_batch(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            gimp_io.gfile_to_path(config.get_property("recipe-file")),
            config.get_property("subfolders"), dry)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if dry:
        Gimp.message(f"試し運転（何も書いていません）：{ok} 件を処理する予定／飛ばすもの {ng} 件。手順：{steps_text}")
    else:
        Gimp.message(f"一括処理：成功 {ok} 件／それ以外 {ng} 件。手順：{steps_text}。結果の一覧：{report.name}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, ok))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, plan))
    return rv


class Batch(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("一括処理（レシピの手順をフォルダに）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの画像に、一括レシピの手順を順にあてて、別のフォルダに書き出します",
                                    "最初は試し運転で、何も書かずに一覧だけを返します。元の画像は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力の外）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("recipe-file", "一括レシピ（JSON）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("subfolders", "サブフォルダにも入る（3 階層まで）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（何も書かずに一覧だけ）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "処理した（試し運転では、処理する予定の）数", None, 0, GLib.MAXINT, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("plan", "元のファイル → 保存するファイル の一覧", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Batch.__gtype__, sys.argv)
