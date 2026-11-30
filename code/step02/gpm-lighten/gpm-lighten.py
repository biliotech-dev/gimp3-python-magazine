#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-16：比較明合成（星の軌跡・花火）

すること
- フォルダの中の写真（JPEG・PNG・TIFF）を、レイヤーモード「比較 (明)」で 1 枚ずつ重ね、新しい画像を作る
- 最初は試し運転：数・大きさ・明るさを調べて知らせるだけ（合成しない）
- 大きさが 1 枚めと違う写真は飛ばす。ほかより明るい写真は知らせる（外すこともできる）

セキュリティと決まり
- 元のファイルは変えない。読むだけで、何も書き出さない（保存は人が GIMP で行う）（T05）
- 読むのは選んだフォルダの直下だけ（サブフォルダに入らない・リンクと隠しファイルを飛ばす）（T04）
- 1 枚ずつ開いてすぐ閉じる。1 回 500 ファイル・1 枚 1 億画素まで（T03）
- できた画像には、元の写真のメタデータ（撮影場所など）をつけない（T09）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, lighten

PLUG_IN_PROC = "plug-in-gpm-lighten"
PLUG_IN_BINARY = "gpm-lighten"


def open_one(path):
    """1 枚を開いて、向きを直し、透明は黒にして 1 枚にまとめ、RGB にする。"""
    img, _ = gimp_io.open_checked(path)
    try:
        gimp_io.apply_orientation(img)
        gimp_io.to_rgb(img)
        gimp_io.flatten_onto(img, "#000000")       # 透明なところは、光のない黒にする
    except Exception:
        img.delete()
        raise
    return img


def brightness(img):
    """明るさ（0〜100）。GIMP のヒストグラムの「輝度」はリニア（光の量）の値なので、R・G・B の平均から計算する。"""
    layer, means = img.get_layers()[0], []
    for ch in (Gimp.HistogramChannel.RED, Gimp.HistogramChannel.GREEN, Gimp.HistogramChannel.BLUE):
        ok, mean, *_ = layer.histogram(ch, 0.0, 1.0)
        means.append(mean if ok else 0.0)
    return lighten.luma_points(*means)


def survey(files, skipped):
    """1 枚ずつ開いて、大きさと明るさを調べる。使える写真の一覧を返す。"""
    shots, first = [], None
    for i, f in enumerate(files):
        gimp_io.progress(i, len(files), f"調べる {i + 1}/{len(files)}：{f.name}")
        try:
            img = open_one(f)
        except Exception as e:
            skipped.append((f.name, gimp_io.short_error(e)))
            continue
        try:
            size = (img.get_width(), img.get_height())
            first = first or size
            why = lighten.size_reason(first, size)
            if why:
                skipped.append((f.name, why))
                continue
            shots.append((f, lighten.Shot(f.name, size[0], size[1], brightness(img))))
        finally:
            img.delete()
    return shots, first


def stack(paths):
    """1 枚ずつ開いて「比較 (明)」で重ねる。全部をレイヤーとして開かない。"""
    base = None
    try:
        for i, f in enumerate(paths):
            gimp_io.progress(i, len(paths), f"重ねる {i + 1}/{len(paths)}：{f.name}")
            img = open_one(f)
            if base is None:
                base = img
                base.undo_disable()
                gimp_io.strip_metadata(base)       # 1 枚めの撮影場所などを、できた画像に残さない
                continue
            try:
                layer = Gimp.Layer.new_from_drawable(img.get_layers()[0], base)
                base.insert_layer(layer, None, 0)
                layer.set_mode(Gimp.LayerMode.LIGHTEN_ONLY)          # 比較 (明)
                base.merge_down(layer, Gimp.MergeType.CLIP_TO_IMAGE)
            finally:
                img.delete()
        base.get_layers()[0].set_name(lighten.result_name(len(paths)))
        base.undo_enable()
    except Exception:
        if base is not None:
            base.delete()
        raise
    return base


def work(in_dir, step, skip_bright, dry_run):
    step = lighten.check_step(int(step))
    if in_dir is None:
        raise ValueError("重ねる写真のフォルダを選んでください")
    src = Path(in_dir)
    if src.is_symlink() or not src.is_dir():
        raise ValueError("フォルダが見つかりません（リンクは使えません）")
    files, skipped = export.list_images(src.resolve(), max_files=lighten.MAX_FILES)
    files, more = lighten.pick(files)
    skipped += more
    shots, first = survey(files, skipped)
    if len(shots) < lighten.MIN_FILES:
        raise ValueError(f"重ねられる写真が {len(shots)} 枚です（{lighten.MIN_FILES} 枚から）")
    info = [s for _, s in shots]
    outs = lighten.bright_outliers(info, step)
    use = [f for f, s in shots if not (skip_bright and s in outs)]
    lines = [("比較明合成（試し運転）：" if dry_run else "比較明合成：") + lighten.describe(len(use), len(skipped), first)]
    lines += lighten.bright_note(info, outs, skip_bright)
    lines += [f"飛ばした：{n}（{why}）" for n, why in skipped]
    lines.append("明るさ（0〜100）：" + "・".join(f"{s.name} {s.bright:.1f}" for s in info))
    if dry_run:
        all_px = lighten.human_bytes(lighten.layers_bytes(len(use), *first))
        lines.append(f"全部をレイヤーとして開くと、画素だけで約 {all_px}。このツールは 1 枚ずつ重ねます")
        lines.append("試し運転なので、合成していません")
        return None, lines, len(use), [s.name for s in outs], skipped
    res = stack(use)
    lines.append("元のファイルは変えていません。保存は、GIMP の「ファイル」から行ってください")
    return res, lines, len(use), [s.name for s in outs], skipped


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "比較明合成",
                                   ["input-folder", "bright-step", "skip-bright", "dry-run"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        res, lines, used, outs, skipped = work(gimp_io.gfile_to_path(config.get_property("input-folder")),
                                               config.get_property("bright-step"),
                                               config.get_property("skip-bright"), config.get_property("dry-run"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if res is not None and config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(res)
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, res))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, used))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, outs))
    rv.insert(5, GObject.Value(GObject.TYPE_STRV, [n for n, _ in skipped]))
    return rv


class Lighten(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("比較明合成（星の軌跡・花火）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("フォルダの写真を「比較 (明)」で重ねて、1 枚の新しい画像を作ります",
                                    "最初は試し運転です。元のファイルは変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "重ねる写真のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("bright-step", "知らせる明るさの差（0〜100。0 は知らせない）", None, 0,
                                   lighten.MAX_STEP, lighten.DEFAULT_STEP, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("skip-bright", "明るすぎる写真を外す", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（調べるだけ。合成しない）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("result", "比較明合成した画像（試し運転では空）", None, True,
                                         GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("used", "重ねた（重ねる）枚数", None, 0, lighten.MAX_FILES, 0,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("bright", "ほかより明るい写真", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("skipped", "飛ばしたファイル", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Lighten.__gtype__, sys.argv)
