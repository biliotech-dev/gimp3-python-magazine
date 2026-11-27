#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-2：EXIF・GPS（撮影場所）の一括確認と削除

「確認だけ」：フォルダの写真に、撮影場所・カメラ・日時などが入っているかを一覧にする。
「消して保存」：情報を消したコピーを、別のフォルダに保存する。保存後に開き直して確かめる。

セキュリティの方針
- 一覧には「あり・なし」だけを書く。緯度・経度などの値は書き写さない（T09）
- 元の写真は変えない。別のフォルダに、上書きせずに保存する（T04・T05）
- 開く前に大きさを確かめる（T03）
- 消したあと、開き直して残っていないかを確かめる。残っていたら保存したファイルを消す
- 「完全に消えた」とは言わない。画像そのものに写っているもの（看板・顔など）は消せない（T17）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-metadata-check"
PLUG_IN_BINARY = "gpm-metadata-check"
REPORT_NAME = "gpm-metadata-report.csv"
CHECK_KEYS = [("gps", "撮影場所(GPS)"), ("location_text", "地名"), ("camera", "カメラ"),
              ("owner_serial", "持ち主・製造番号"), ("datetime", "撮影日時"),
              ("thumbnail", "縮小画像"), ("comment", "コメント")]
SENSITIVE = [k for k, _ in CHECK_KEYS]
# 消して保存するときの形式（JPEG は JPEG のまま、GIF・BMP・TIFF は PNG にする）
CLEAN_FORMAT = {"jpeg": "jpeg", "png": "png", "webp": "webp",
                "gif": "png", "bmp": "png", "tiff": "png"}
CLEAN_QUALITY = 95


def yes_no(v):
    return "あり" if v else "なし"


def check_folder(src_dir, dst_dir, clean):
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir)

    def work(src):
        img, info = gimp_io.open_checked(src)
        saved = ""
        try:
            summary = gimp_io.metadata_summary(img)
            if clean:
                if info.format == "gif" and len(img.get_layers()) > 1:
                    raise ValueError("アニメーションGIFは対象外です")
                gimp_io.apply_orientation(img)        # 横倒しを防ぐため、先に回す
                gimp_io.to_rgb(img)
                gimp_io.merge_layers(img)
                gimp_io.strip_metadata(img)
                fmt = CLEAN_FORMAT[info.format]
                out = export.reserve_output(dst_dir, export.output_name(src, fmt, "_clean"))
                try:
                    gimp_io.export_image(img, out, fmt, CLEAN_QUALITY, keep_color_profile=True)
                    verify_clean(out)
                except Exception:
                    if out.exists():
                        out.unlink()                  # 確かめられなかったものは残さない
                    raise
                saved = out.name
        finally:
            img.delete()
        return [yes_no(summary[k]) for k in SENSITIVE] + [saved]

    rows = gimp_io.run_each(files, work, "確認" if not clean else "消して保存")
    rows = [r if r[1] == "OK" else r[:2] + [""] * len(SENSITIVE) + [r[2]] for r in rows]
    rows += [[name, "飛ばした"] + [""] * len(SENSITIVE) + [reason] for name, reason in skipped]
    report = export.reserve_output(dst_dir, REPORT_NAME)
    header = ["ファイル", "結果"] + [label for _, label in CHECK_KEYS] + ["保存したファイル／理由"]
    write_report(report, header, rows)
    found = sum(1 for r in rows if r[1] == "OK" and r[2] == "あり")
    return len(rows), found, report


def verify_clean(path):
    """保存したファイルを開き直し、個人につながる情報が残っていないかを確かめる。"""
    img, _ = gimp_io.open_checked(path)
    try:
        left = [k for k, v in gimp_io.metadata_summary(img).items() if v and k in SENSITIVE]
    finally:
        img.delete()
    if left:
        raise RuntimeError(f"消したはずの情報が残っています: {', '.join(left)}")


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "EXIF・GPSの確認と削除",
                                   ["input-folder", "output-folder", "mode"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        total, found, report = check_folder(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            config.get_property("mode") == "clean")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"EXIF・GPSの確認：{total} 件中、撮影場所ありは {found} 件。結果の一覧：{report.name}")
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class MetadataCheck(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("EXIF・GPS（撮影場所）の確認と削除...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("写真に撮影場所などが入っていないかを調べ、消したコピーを作ります",
                                    "元の写真は変えません。一覧には「あり・なし」だけを書きます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "調べるフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "一覧と保存先のフォルダ（入力とは別）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("check", 0, "確認だけ", "一覧だけを作ります")
        choice.add("clean", 1, "消して保存", "情報を消したコピーを保存します")
        procedure.add_choice_argument("mode", "すること", None, choice, "check",
                                      GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MetadataCheck.__gtype__, sys.argv)
