#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-3：CSV から差し込んで書き出す（データ駆動グラフィック）

すること
- 開いている画像をテンプレートにする。名前を「{列の名前}」にしたレイヤーが差し込む場所
  - 文字レイヤー：CSV のその列の文字にする。枠からはみ出すときは、文字を小さくして収める（6 割まで）
  - ふつうのレイヤー：CSV に書いた画像を、レイヤーの枠に収めて真ん中に置く
- CSV の 1 行ごとに、画像の複製に差し込んで書き出す。最初は試し運転（一覧だけ）

セキュリティと決まり
- CSV は信用できないファイルとして、大きさ・行・列・文字を確かめる。文字はマークアップとして読まない（T03）
- 画像は CSV のフォルダの中だけ。「../」・絶対パス・リンクは断る。開く前に大きさを見る（T03・T04）
- 書き出しは選んだフォルダの直下だけ。同じ名前は「 (2)」。開いている画像は変えない（T04・T05）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, Gio, GLib, GObject

from gpm_core import export, gimp_io, merge
from gpm_core.imageinfo import read_image_info
from gpm_core.safety import check_image_size

PLUG_IN_PROC = "plug-in-gpm-merge"
PLUG_IN_BINARY = "gpm-merge"
FIELDS = ["csv-file", "output-folder", "name-column", "export", "quality", "dry-run"]


def all_layers(layers):
    for layer in layers:
        yield layer
        if layer.is_group():
            yield from all_layers(layer.get_children())


def find_places(image):
    """（文字の場所, 画像の場所, 使えない場所の理由）。場所は (列の名前, レイヤーの名前) のリスト。"""
    texts, images, bad = [], [], []
    for layer in all_layers(image.get_layers()):
        field = merge.placeholder(layer.get_name())
        if field is None:
            continue
        if isinstance(layer, Gimp.TextLayer):
            if layer.get_markup():
                bad.append(f"「{layer.get_name()}」は一部に飾り（太字など）がある文字レイヤーです。"
                           "差し込むと飾りが消えるので、レイヤー全体の設定で飾ってください")
            texts.append(field)
        elif layer.is_group():
            bad.append(f"「{layer.get_name()}」はグループです。差し込めるのは文字レイヤーとふつうのレイヤーです")
        else:
            images.append(field)
    return texts, images, bad


def text_box_width(image, layer, measure, size):
    """文字が使える幅。枠を決めた文字レイヤーは枠の幅、決めていなければ画像の右端まで。

    GIMP 3.2.8 の Python からは「枠を決めたか」を読めないので、いまの文字の幅とレイヤーの幅を比べる。
    """
    natural = max(measure(line, size) for line in (layer.get_text() or " ").split("\n"))
    if layer.get_width() > natural + 8:
        return layer.get_width()
    _ok, x, _y = layer.get_offsets()
    return image.get_width() - x


def put_text(image, layer, value):
    font = layer.get_font()
    size, unit = layer.get_font_size()
    measure = lambda t, s: Gimp.text_get_extents_font(t or " ", s, font)[1]  # noqa: E731
    new = merge.fit_size(value, size, text_box_width(image, layer, measure, size), measure)
    if new is None:
        raise merge.MergeError(f"「{value[:20]}」は、文字を 6 割まで小さくしても枠に収まりません")
    if new != size:
        layer.set_font_size(new, unit)
    layer.set_text(value)
    return new != size


def put_image(image, layer, path):
    info = read_image_info(path)
    check_image_size(info.width, info.height)
    pic = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, image, Gio.File.new_for_path(str(path)))
    _ok, x, y = layer.get_offsets()
    bw, bh = layer.get_width(), layer.get_height()
    w, h, dx, dy = merge.contain(pic.get_width(), pic.get_height(), bw, bh)
    image.insert_layer(pic, layer.get_parent(), image.get_item_position(layer))
    pic.scale(w, h, False)
    pic.set_offsets(x + dx, y + dy)
    pic.set_name(layer.get_name())
    image.remove_layer(layer)


def fill(image, row, csv_dir):
    """画像（複製）に 1 行を差し込む。小さくした文字の数を返す。"""
    shrunk = 0
    for layer in list(all_layers(image.get_layers())):
        field = merge.placeholder(layer.get_name())
        if field is None or field not in row:
            continue
        if isinstance(layer, Gimp.TextLayer):
            shrunk += put_text(image, layer, row[field])
        elif not layer.is_group():
            put_image(image, layer, merge.image_path(csv_dir, row[field]))
    return shrunk


def read_csv(path):
    if path is None:
        raise ValueError("CSV のファイルを選んでください")
    if path.is_symlink() or not path.is_file():
        raise ValueError("CSV のファイルが見つかりません（リンクは使えません）")
    if path.stat().st_size > merge.MAX_BYTES:
        raise ValueError(f"CSV が大きすぎます（上限 {merge.MAX_BYTES // 1024}KB）")
    text, enc = merge.decode_csv(path.read_bytes())
    header, rows = merge.read_table(text)
    return header, rows, enc


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "CSV から差し込んで書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    written = 0
    try:
        csv_path = gimp_io.gfile_to_path(g("csv-file"))
        header, rows, enc = read_csv(csv_path)
        texts, images, bad = find_places(image)
        if bad:
            raise merge.MergeError(bad[0])
        if not texts and not images:
            raise merge.MergeError("名前を「{列の名前}」にしたレイヤーがありません")
        missing, _unused = merge.match_fields(header, texts + images)
        if missing:
            raise merge.MergeError(f"CSV にない列があります：{'・'.join(missing)}")
        column = (g("name-column") or "").strip()
        if column and column not in header:
            raise merge.MergeError(f"ファイル名に使う列「{column}」が CSV にありません")
        fmt = g("export")
        lines = merge.describe(header, rows, enc, texts, images, column)
        if g("dry-run"):
            lines.append("試し運転です。ファイルは作っていません")
        else:
            out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
            digits = max(3, len(str(len(rows))))
            for i, row in enumerate(rows, 1):
                dup = flat = target = None
                try:
                    dup = image.duplicate()
                    shrunk = fill(dup, row, csv_path.parent)
                    flat = gimp_io.visible_copy(dup, fmt)
                    target = export.reserve_output(out_dir, merge.output_stem(row, column, i, digits)
                                                   + export.FORMAT_EXT[fmt])
                    gimp_io.export_image(flat, target, fmt, g("quality"))
                    written += 1
                    lines.append(f"  {i} 行目 → {target.name}" + (f"（文字を小さくした {shrunk} か所）" if shrunk else ""))
                except Exception as e:
                    if target is not None:
                        export.release_output(target)
                    lines.append(f"  × {i} 行目：{gimp_io.short_error(e)}")
                finally:
                    for im in (flat, dup):
                        if im is not None:
                            im.delete()
            lines.append(f"書き出し {written} 個／{len(rows)} 行。開いている画像は変えていません")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, written))
    return rv


class Merge(Gimp.PlugIn):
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
        procedure.set_menu_label("CSV から差し込んで書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("名前を {列の名前} にしたレイヤーに、CSV の 1 行ずつを差し込んで書き出します",
                                    "開いている画像は変えません。同じ名前のファイルは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("csv-file", "CSV のファイル", None, Gimp.FileChooserAction.OPEN, False, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("name-column", "ファイル名に使う列（空なら行の番号）", None, "",
                                      GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        for i, k in enumerate(("png", "jpeg")):
            fmt.add(k, i, k.upper(), "")
        procedure.add_choice_argument("export", "書き出しの形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "JPEG の品質", None, 1, 100, 90, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（一覧だけ）", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "書き出した数", None, 0, 100000, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Merge.__gtype__, sys.argv)
