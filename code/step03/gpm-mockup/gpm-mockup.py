#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-14：スマートオブジェクト風の差し替え（Photoshop のスマートオブジェクトの「内容を置き換え」の代わり）

すること
- モックアップの画像で選んだリンクレイヤー（GIMP 3.2）の中身を、フォルダの中のデザインに 1 枚ずつ差し替える
- 差し替えるたびに、パスで打った 4 点（パスを選んでいなければ、レイヤーのいまの四角）に合わせて変形し直す
- 1 枚ずつ、別のフォルダに書き出す。開いている画像は変えない（複製で作業して、すぐ消す）

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- リンクするのは PNG・JPEG・WebP だけ。ファイルの先頭を読んで確かめる。動く PNG・WebP とリンク（シンボリックリンク）は使わない
- 差し替えたあとに、リンク先とレイヤーの大きさを確かめる（GIMP は、差し替えに失敗しても前の絵のまま残すため）
- 書き出しは上書きしない。書き出すフォルダは、デザインのフォルダの外だけ
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import annotate, export, gimp_io, mockup, perspective

PLUG_IN_PROC = "plug-in-gpm-mockup"
PLUG_IN_BINARY = "gpm-mockup"
FIELDS = ["input-folder", "output-folder", "format"]
FORMATS = {"png": "PNG", "jpeg": "JPEG"}


def chain_of(image, layer):
    """レイヤーの場所（外側のグループから順に、上から何番目か）。"""
    chain = []
    item = layer
    while item is not None:
        chain.append(image.get_item_position(item))
        item = item.get_parent()
    return list(reversed(chain))


def find(image, chain):
    layers = image.get_layers()
    item = None
    for i in chain:
        item = layers[i]
        layers = item.get_children() if item.is_group() else []
    return item


def target_quad(image, layer):
    paths = image.get_selected_paths()
    if paths:
        pts = []
        for sid in paths[0].get_strokes():
            _type, cps, _closed = paths[0].stroke_get_points(sid)
            pts += annotate.anchors(cps)
        if len(pts) != 4:
            raise ValueError(f"パスの点が {len(pts)} 個です。デザインを置く場所の四隅に、4 点だけ打ってください")
        quad = perspective.order_corners(pts)
        source = "パスの 4 点"
    else:
        _ok, x, y = layer.get_offsets()
        quad = mockup.box_quad(x, y, layer.get_width(), layer.get_height())
        source = "レイヤーのいまの四角"
    perspective.check_quad(quad, image.get_width(), image.get_height())
    return quad, source


def make_one(image, chain, quad, design, info, key, target, fmt):
    dup = image.duplicate()
    try:
        link = find(dup, chain)
        try:
            link.set_file(Gio.File.new_for_path(str(design)))
        except Exception:
            pass                                             # 失敗しても、下の確かめで止める
        link = find(dup, chain)
        got = link.get_file()
        mockup.check_replaced(design, got.get_path() if got else None, (info.width, info.height),
                              (link.get_width(), link.get_height()), key)
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
            Gimp.context_set_transform_resize(Gimp.TransformResize.ADJUST)
            link.transform_perspective(*perspective.gimp_args(quad))      # 差し替えるたびに、変形し直す
        finally:
            Gimp.context_pop()
        if fmt == "jpeg":
            gimp_io.flatten_onto(dup, "#FFFFFF")
        else:
            gimp_io.merge_layers(dup)
        gimp_io.export_image(dup, target, fmt)
    finally:
        dup.delete()


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "モックアップに差し替えて書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    made = []
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.LinkLayer):
            raise ValueError("差し替えるリンクレイヤーを 1 つだけ選んでください（「ファイル」→「レイヤーリンクとして開く...」で作れます）")
        layer = drawables[0]
        src, dst = mockup.check_folders(gimp_io.gfile_to_path(g("input-folder")), gimp_io.gfile_to_path(g("output-folder")))
        designs, skipped = mockup.list_designs(src)
        if not designs:
            raise ValueError("差し替えられるデザインがありません（PNG・JPEG・WebP）")
        quad, source = target_quad(image, layer)              # 1 枚目の前に、全部を確かめる
        chain = chain_of(image, layer)
        fmt = g("format")
        name = image.get_name() or "mockup"
        lines = [f"{len(designs)} 枚を差し替えます（置く場所：{source}）"]
        for i, (design, info, key) in enumerate(designs):
            gimp_io.progress(i, len(designs), design.name)
            target = export.reserve_output(dst, mockup.output_name(name, design, export.FORMAT_EXT[fmt]))
            try:
                make_one(image, chain, quad, design, info, key, target, fmt)
            except Exception as e:
                export.release_output(target)
                skipped.append((design.name, gimp_io.short_error(e)))
                continue
            made.append(target.name)
            lines.append(f"  ○ {design.name} → {target.name}")
        for nm, why in skipped:
            lines.append(f"  × {nm}：{why}")
        lines.append(f"書き出し {len(made)} 枚・飛ばした {len(skipped)} 枚。開いている画像は変えていません")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, len(made)))
    return rv


class Mockup(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("*")
        procedure.set_menu_label("モックアップに差し替えて書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("選んだリンクレイヤーの中身を、フォルダのデザインに 1 枚ずつ差し替えて書き出します",
                                    "パスの 4 点（なければレイヤーのいまの四角）に合わせて変形し直します。開いている画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("input-folder", "デザインのフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ（デザインのフォルダの外）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        for i, (k, label) in enumerate(FORMATS.items()):
            fmt.add(k, i, label, "")
        procedure.add_choice_argument("format", "書き出す形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "書き出した枚数", None, 0, 100000, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Mockup.__gtype__, sys.argv)
