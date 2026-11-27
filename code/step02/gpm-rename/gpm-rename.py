#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-9：一括リネーム（連番・撮影日・商品コードで、新しい名前のコピーを作る）

すること
- フォルダの画像を、名前のひな形（例：{date}_{n:3}）で決めた新しい名前にして、別のフォルダへコピーする
  印：{n}（連番）・{n:3}（けた数つき）・{name}（元の名前）・{date}（撮影日）・{time}（撮影時刻）・{code}（商品コード）
- 並べ方：元の名前の順（IMG_2 が IMG_10 より先）／撮影日の順
- 撮影日は JPEG の Exif（DateTimeOriginal、なければ DateTime）を、先頭だけ読んで使う。画像は開かない
- 試し運転（最初の値）：何も書かずに「元の名前 → 新しい名前」の一覧を返す
- 本番：計画が全部そろったときだけコピーし、結果の一覧（CSV）を保存先に残す
- 位置情報を消す（最初はオフ）：オンにすると、JPEG の Exif の GPS・サムネイル、XMP の位置情報（GPS・地名）、
  IPTC（作者・著作権の欄も）を消したコピーを書く。XMP の作者・著作権と撮影日時は残る

セキュリティと決まり
- 元のファイルは、名前も中身も変えない。名前を変えるのではなく、新しい名前でコピーする（T05）
- 保存先が入力の中、入力が保存先の中、のどちらも断る。リンクは飛ばす。保存先のフォルダの外には書かない（T04）
- 新しい名前は、どの OS でも使える形だけ。大文字・小文字だけ違う名前も同じとみなし、1 つでも重なれば全部止める（T05）
- 保存先に同じ名前（NFC にそろえて、大文字・小文字も同じとみなす）があれば、1 つもコピーしない。上書きしない（T05）
- コピーが途中で失敗したら、この回で作ったファイルだけを消して元に戻す（T05）
- 最初の値では中身をそのままコピーするので、位置情報も残る。Exif の GPS と XMP の緯度・経度を探し、
  一覧に「位置情報あり」と出す。消す設定は JPEG だけで、消せないもの（JPEG 以外・拡張 XMP）は、計画の段階で止める（T09）
- 商品コードの CSV は 64KB・1000 行まで。英数字と「-」「_」だけ。一覧（CSV）は式として動かないようにする（T07）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import batch, export, gimp_io, location, rename
from gpm_core.imageinfo import read_exif_basics
from gpm_core.report import write_report
from gpm_core.strictjson import RecipeError, read_text_file

PLUG_IN_PROC = "plug-in-gpm-rename"
PLUG_IN_BINARY = "gpm-rename"
REPORT_NAME = "gpm-rename-report.csv"
HEADER = ["元のファイル", "結果", "新しい名前／理由", "位置情報"]


def load_codes(path):
    if path is None:
        return None
    try:
        return rename.load_codes_text(read_text_file(path, rename.MAX_CODES_BYTES))
    except RecipeError as e:
        raise rename.RenameError(str(e).replace("レシピ", "商品コードの CSV")) from None


def run_rename(src_dir, dst_dir, template, start, sort, codes_file, strip, dry_run):
    codes = load_codes(codes_file)
    rename.parse_template(template)             # 先にひな形を確かめる（フォルダを読む前に）
    src, dst = batch.check_folders(src_dir, dst_dir)
    files, skipped = batch.walk_images(src, False)
    items = []
    for i, rel in enumerate(files):
        gimp_io.progress(i, len(files), f"撮影日と位置情報を読む {i + 1}/{len(files)}: {rel.name}")
        try:
            info = read_exif_basics(src / rel)
            found = location.find_location(src / rel)
        except OSError:
            info, found = {"date": None, "time": None, "gps": False}, set()
        if info["gps"]:
            found.add("exif")
        items.append(rename.Item(rel.as_posix(), info["date"], info["time"], bool(found), location.describe(found)))
    rows, ok = rename.make_plan(items, template, start, sort, codes)
    ok = rename.mark_taken(rows, [p.name for p in dst.iterdir()]) and ok
    ok = rename.plan_strip(rows, src, strip) and ok
    plan = [rename.describe_row(r) for r in rows] + [f"{s} → 飛ばした：{why}" for s, why in skipped]
    gps = sum(1 for r in rows if r.gps)
    if dry_run:
        return ok, 0, len(rows), gps, plan, None
    if not ok:
        bad = sum(1 for r in rows if r.reason)
        raise rename.RenameError(f"新しい名前を決められないファイルが {bad} 件あるので、1 つもコピーしていません。"
                                 "試し運転の一覧で理由を確かめてください")
    copied = rename.copy_all(src, dst, rows, gimp_io.progress)   # 途中で失敗したら、作った分を消して CopyError
    gimp_io.progress(len(rows), len(rows), "完了")
    out_rows = [[r.src, "OK", r.new, rename.gps_cell(r)] for r in rows]
    out_rows += [[s, "飛ばした", why, ""] for s, why in skipped]
    report = export.reserve_output(dst, REPORT_NAME)
    write_report(report, HEADER, out_rows)
    return ok, copied, len(rows), gps, plan, report


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "一括リネーム",
                                   ["input-folder", "output-folder", "template", "start", "sort", "codes-file",
                                    "strip-location", "dry-run"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    dry = config.get_property("dry-run")
    try:
        ok, copied, total, gps, plan, report = run_rename(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("template"), config.get_property("start"),
            config.get_property("sort"),
            gimp_io.gfile_to_path(config.get_property("codes-file")),
            config.get_property("strip-location"), dry)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if config.get_property("strip-location"):
        note = (f"位置情報のあるファイル {gps} 件（位置情報と、IPTC・サムネイルを消してコピーします。"
                "作者・著作権の IPTC 欄も消えます）。") if gps else ""
    else:
        note = f"位置情報のあるファイル {gps} 件（中身はそのままコピーするので、位置情報も残ります）。" if gps else ""
    if dry:
        head = "すべて新しい名前を決められました" if ok else "新しい名前を決められないファイルがあります（本番ではコピーしません）"
        Gimp.message(f"試し運転（何も書いていません）：{total} 件。{head}。{note}")
    else:
        Gimp.message(f"一括リネーム：{copied}/{total} 件をコピーしました。{note}結果の一覧：{report.name}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, copied))
    rv.insert(2, GObject.Value(GObject.TYPE_BOOLEAN, ok))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, plan))
    return rv


class Rename(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("一括リネーム（新しい名前でコピー）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの画像を、連番・撮影日・商品コードで決めた新しい名前にして、別のフォルダへコピーします",
                                    "元のファイルは変えません。最初は試し運転で、何も書かずに一覧だけを返します。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力の外）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("template", "名前のひな形（{n} {n:3} {name} {date} {time} {code}）", None,
                                      "{date}_{n:3}", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("start", "連番の始まり", None, 0, 99999, 1, GObject.ParamFlags.READWRITE)
        sort = Gimp.Choice.new()
        for i, key in enumerate(rename.SORTS):
            sort.add(key, i, rename.SORT_NAMES[key], "")
        procedure.add_choice_argument("sort", "並べ方", None, sort, "name", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("codes-file", "商品コードの CSV（{code} を使うときだけ）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("strip-location", "位置情報を消してコピー（JPEG だけ）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（何も書かずに一覧だけ）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "コピーした数（試し運転では 0）", None, 0, GLib.MAXINT, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_boolean_return_value("ready", "すべて新しい名前を決められたか", None, False,
                                           GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("plan", "元の名前 → 新しい名前 の一覧", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Rename.__gtype__, sys.argv)
