#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-5：透かし（文字・ロゴ）を、決めた設定で入れる

すること
- 「透かしプリセット」（JSON）に書いた文字・ロゴ・場所・大きさ・不透明度で、透かしを入れる
  - 開いている画像：「GPM 透かし」グループの新しいレイヤーとして足す（グループを消せば元どおり）
  - フォルダ：画像ごとに透かしを入れて、別のフォルダに書き出す（元の画像は変えない）
- 大きさと余白は、画像の短い辺に対する %。場所は 9 か所か、敷きつめ（tile）

セキュリティと決まり
- プリセットは JSON だけ。知らない項目・範囲外の値・2 回書き・制御文字は断る。eval しない（T07）
- ロゴは、プリセットと同じフォルダのファイル名だけ。区切り・「..」・リンクは断る。開く前に大きさを確かめる（T03・T04）
- フォルダの処理は、保存先が入力と同じ・入れ子なら断る。リンク・隠しファイルは理由つきで飛ばす。上書きしない（T04・T05）
- メタデータは書き出さない。結果の一覧（CSV）は式として動かないようにする
- 文字は、いま選ばれているフォントで書く。フォントは同梱しない。ネットにつながない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import batch, export, gimp_io, watermark
from gpm_core.report import write_report

PROC_IMAGE = "plug-in-gpm-watermark"
PROC_FOLDER = "plug-in-gpm-watermark-folder"
PLUG_IN_BINARY = "gpm-watermark"
GROUP_NAME = "GPM 透かし"
REPORT_NAME = "gpm-watermark-report.csv"


def make_parts(img, preset, size_px, parent):
    """ロゴと文字のレイヤーを parent に入れて、[(レイヤー, 幅, 高さ)] を返す。"""
    parts = []
    if preset.logo:
        logo_img, _ = gimp_io.open_checked(preset.logo, max_side=watermark.MAX_LOGO_SIDE)
        try:
            gimp_io.to_rgb(logo_img)
            gimp_io.merge_layers(logo_img)
            logo = Gimp.Layer.new_from_drawable(logo_img.get_layers()[0], img)
        finally:
            logo_img.delete()
        img.insert_layer(logo, parent, 0)
        logo.set_name("ロゴ")
        if not logo.has_alpha():
            logo.add_alpha()
        w = max(1, round(logo.get_width() * size_px / logo.get_height()))
        logo.scale(w, size_px, False)
        parts.append(logo)
    if preset.text.strip():
        font = Gimp.context_get_font()          # いま選ばれているフォント。フォントは同梱しない
        text = Gimp.TextLayer.new(img, preset.text, font, float(size_px), Gimp.Unit.pixel())
        img.insert_layer(text, parent, 0)
        text.set_color(Gegl.Color.new(preset.color))
        parts.append(text)
    return parts


def arrange(parts, x, y, space):
    """parts を左から横に並べる（高さの真ん中をそろえる）。全体の (幅, 高さ) を返す。"""
    h = max(p.get_height() for p in parts)
    cx = x
    for p in parts:
        p.set_offsets(cx, y + (h - p.get_height()) // 2)
        cx += p.get_width() + space
    return cx - space - x, h


def add_watermark(img, preset):
    """img のいちばん上に「GPM 透かし」グループを足して返す。画素そのものは変えない。"""
    W, H = img.get_width(), img.get_height()
    short = min(W, H)
    size_px = watermark.pct_px(short, preset.size)
    margin_px = watermark.pct_px(short, preset.margin) if preset.margin else 0
    group = Gimp.GroupLayer.new(img, GROUP_NAME)
    img.insert_layer(group, None, 0)
    try:
        group.set_opacity(float(preset.opacity))
        parts = make_parts(img, preset, size_px, group)
        space = size_px // 3
        if preset.position != "tile":
            w, h = arrange(parts, 0, 0, space)
            x, y = watermark.anchor_xy(W, H, w, h, preset.position, margin_px)
            arrange(parts, x, y, space)
            return group
        # 敷きつめ：1 つにまとめた透かしの画素を、決めた位置に写す
        arrange(parts, 0, 0, space)
        work = Gimp.GroupLayer.new(img, "作業中")
        img.insert_layer(work, group, 0)
        for p in parts:
            img.reorder_item(p, work, 0)
        mark = work.merge()
        mw, mh = mark.get_width(), mark.get_height()
        data = bytes(mark.get_buffer().get(Gegl.Rectangle.new(0, 0, mw, mh), 1.0, "R'G'B'A u8",
                                           Gegl.AbyssPolicy.NONE))
        img.remove_layer(mark)
        tile = Gimp.Layer.new(img, "透かし（敷きつめ）", W, H, Gimp.ImageType.RGBA_IMAGE, 100,
                              Gimp.LayerMode.NORMAL)
        img.insert_layer(tile, group, 0)
        tile.fill(Gimp.FillType.TRANSPARENT)
        buf = tile.get_buffer()
        for x, y in watermark.tile_xy(W, H, mw, mh, preset.gap):
            c = watermark.clip_rect(x, y, mw, mh, W, H)
            if c is None:
                continue
            sx, sy, dx, dy, cw, ch = c
            rows = b"".join(data[((sy + r) * mw + sx) * 4:((sy + r) * mw + sx + cw) * 4] for r in range(ch))
            buf.set(Gegl.Rectangle.new(dx, dy, cw, ch), "R'G'B'A u8", rows)
        buf.flush()
        tile.update(0, 0, W, H)
        return group
    except Exception:
        img.remove_layer(group)            # 作りかけは残さない
        raise


def run_image(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "透かし", ["preset-file"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        path = gimp_io.gfile_to_path(config.get_property("preset-file"))
        if path is None:
            raise ValueError("透かしプリセット（JSON）のファイルを選んでください")
        preset = watermark.load_preset_file(path)
        image.undo_group_start()
        try:
            group = add_watermark(image, preset)
        finally:
            image.undo_group_end()
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.displays_flush()
    Gimp.message(f"「{GROUP_NAME}」を足しました（{watermark.describe(preset)}）。消せば元どおりです")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, group))
    return rv


def run_folder_batch(src_dir, dst_dir, preset_file):
    if preset_file is None:
        raise ValueError("透かしプリセット（JSON）のファイルを選んでください")
    preset = watermark.load_preset_file(preset_file)
    src, dst = batch.check_folders(src_dir, dst_dir)
    files, skipped = batch.walk_images(src, subfolders=False)
    files, logo_skipped = watermark.split_logo_files(src, files, preset.logo)  # ロゴ自身に透かしを入れない
    skipped = logo_skipped + skipped
    rows = []
    for i, rel in enumerate(files):
        gimp_io.progress(i, len(files), f"透かし {i + 1}/{len(files)}: {rel.name}")
        try:
            img, info = gimp_io.open_checked(src / rel)
            try:
                if info.format == "gif" and len(img.get_layers()) > 1:
                    raise ValueError("アニメーションGIFは対象外です（1枚目だけになるのを防ぐため）")
                gimp_io.apply_orientation(img)
                gimp_io.to_rgb(img)
                gimp_io.merge_layers(img)
                add_watermark(img, preset)
                if preset.fmt == "jpeg":
                    gimp_io.flatten_onto(img, "#FFFFFF")
                else:
                    gimp_io.merge_layers(img)
                gimp_io.strip_metadata(img)
                out = export.reserve_output(dst, export.output_name(rel, preset.fmt, preset.suffix))
                try:
                    gimp_io.export_image(img, out, preset.fmt, preset.quality)
                except Exception:
                    export.release_output(out)
                    raise
                rows.append([rel.as_posix(), "OK", out.name, f"{img.get_width()}x{img.get_height()}"])
            finally:
                img.delete()
        except Exception as e:  # 1枚の失敗で全体を止めない
            rows.append([rel.as_posix(), "NG", gimp_io.short_error(e), ""])
    gimp_io.progress(len(files), len(files), "完了")
    rows += [[r, "飛ばした", reason, ""] for r, reason in skipped]
    report = export.reserve_output(dst, REPORT_NAME)
    write_report(report, ["元のファイル", "結果", "保存したファイル／理由", "大きさ"], rows)
    ok = sum(1 for r in rows if r[1] == "OK")
    return ok, len(rows) - ok, report, preset


def run_folder(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "透かし（フォルダ）",
                                   ["input-folder", "output-folder", "preset-file"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        ok, ng, report, preset = run_folder_batch(
            gimp_io.gfile_to_path(config.get_property("input-folder")),
            gimp_io.gfile_to_path(config.get_property("output-folder")),
            gimp_io.gfile_to_path(config.get_property("preset-file")))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(f"透かし：成功 {ok} 件／それ以外 {ng} 件（{watermark.describe(preset)}）。結果の一覧：{report.name}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, ok))
    return rv


class Watermark(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_IMAGE, PROC_FOLDER]

    def do_create_procedure(self, name):
        if name == PROC_IMAGE:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_image, None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                           Gimp.ProcedureSensitivityMask.DRAWABLES |
                                           Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
            procedure.set_menu_label("透かし...")
            procedure.add_menu_path("<Image>/Layer/GPM")
            procedure.set_documentation("透かしプリセットの文字・ロゴを、新しいレイヤーとして足します",
                                        "「GPM 透かし」グループに入れます。画素そのものは変えません。", None)
            procedure.add_layer_return_value("group", "足したグループ", None, False, GObject.ParamFlags.READWRITE)
        elif name == PROC_FOLDER:
            procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_folder, None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
            procedure.set_menu_label("透かし（フォルダにまとめて）...")
            procedure.add_menu_path("<Image>/File/GPM")
            procedure.set_documentation("フォルダの画像に透かしを入れて、別のフォルダに書き出します",
                                        "元の画像は変えません。メタデータは書き出しません。", None)
            procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                        Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("input-folder", "入力のフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                        GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("output-folder", "保存先のフォルダ（入力の外）", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                        GObject.ParamFlags.READWRITE)
            procedure.add_int_return_value("count", "書き出した数", None, 0, GLib.MAXINT, 0,
                                           GObject.ParamFlags.READWRITE)
        else:
            return None
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("preset-file", "透かしプリセット（JSON）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Watermark.__gtype__, sys.argv)
