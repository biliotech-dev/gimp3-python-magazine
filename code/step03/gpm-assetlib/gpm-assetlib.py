#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-31：素材ライブラリ（Photoshop の Creative Cloud ライブラリの代わり）

すること
- 「素材ライブラリに登録...」：選んだレイヤーを PNG にして、選んだフォルダに「<ID>.png」と「<ID>.json」で書く
- 「素材ライブラリから置く...」：名前・タグ・ID（後ろの 8 けた）で探し、見つかった素材を新しいレイヤーとして真ん中に置く
- どちらも既定は「見るだけ」

決まり
- ネットにはつながない。フォルダを Google ドライブや Dropbox のアプリで同期すれば、チームで共有できる（同期はそのアプリがする）
- 目次のファイルは作らず、素材ごとに別のファイルにする（同時の登録で消えない）。上書きしない
- 共有フォルダの中身は、ほかの人が書いたもの。名前は ID だけで決め、リンク・大きさ・PNG の見出し・ハッシュを確かめてから置く
"""
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import assetlib, gimp_io, safety

PROC_ADD = "plug-in-gpm-assetlib-add"
PROC_PLACE = "plug-in-gpm-assetlib-place"
PLUG_IN_BINARY = "gpm-assetlib"
ADD_FIELDS = ["library", "name", "tags", "preview"]
PLACE_FIELDS = ["library", "query", "preview"]


def ret(procedure, lines, run_mode):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:60]))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def fail(procedure, e):
    return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))


def real_place_line(chosen, lib):
    """選んだ場所が、リンクを解いた本当の場所とちがうときだけ、1 行で知らせる。"""
    return [f"選んだフォルダは、本当の場所 {lib} で使います（上のフォルダのリンクを解きました）"] if Path(chosen) != lib else []


def add(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "素材ライブラリに登録", ADD_FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    work = None
    try:
        chosen = gimp_io.gfile_to_path(g("library"))
        lib = assetlib.check_library(chosen)
        layers = [d for d in drawables if isinstance(d, Gimp.Layer)] or list(image.get_selected_layers())
        if len(layers) != 1:
            raise ValueError("登録するレイヤーを 1 つだけ選んでください")
        layer = layers[0]
        name = assetlib.clean_name(g("name") or layer.get_name())
        tags = assetlib.parse_tags(g("tags"))
        w, h = layer.get_width(), layer.get_height()
        lines = [f"名前「{name}」・タグ {tags}・{w}×{h}（レイヤーの大きさ。キャンバスの外は入れない）"] + real_place_line(chosen, lib)
        if g("preview"):
            lines.insert(0, f"まだ登録していません（「見るだけ」をオフにすると、{lib.name} に PNG と JSON を 1 つずつ書きます）")
            return ret(procedure, lines, run_mode)
        frame = gimp_io.layer_to_image(image, layer, fit="layer")    # 元の画像は変えない。メタデータは入れない
        if frame is None:
            raise ValueError("レイヤーに、キャンバスの中の部分がありません")
        work = Path(tempfile.mkdtemp(prefix="gpm-assetlib-"))
        try:
            gimp_io.export_image(frame, work / "item.png", "png")
        finally:
            frame.delete()
        item = assetlib.write_item(lib, work / "item.png", name, tags)
        lines.insert(0, f"登録しました：{item.png} と {item.id}.json（{item.width}×{item.height}）")
    except Exception as e:
        return fail(procedure, e)
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    return ret(procedure, lines, run_mode)


def place(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "素材ライブラリから置く", PLACE_FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    work = None
    try:
        chosen = gimp_io.gfile_to_path(g("library"))
        lib = assetlib.check_library(chosen)
        items, skipped = assetlib.list_items(lib)
        hits = assetlib.find(items, g("query"))
        lines = [f"ライブラリの素材 {len(items)} 個のうち、「{safety.clean_text(g('query'))[:30]}」に合うもの {len(hits)} 個"]
        lines += [f"・{i.name}　タグ {i.tags}　{i.width}×{i.height}　ID …{i.id[-8:]}" for i in hits[:20]]
        lines += real_place_line(chosen, lib)
        if skipped:
            lines.append(f"読まなかったもの {len(skipped)} 個：" + " ／ ".join(skipped[:5]))
        if g("preview"):
            lines.insert(0, "まだ置いていません（「見るだけ」をオフにすると、合うものが 1 つのとき置きます）")
            return ret(procedure, lines, run_mode)
        if len(hits) != 1:
            raise ValueError(assetlib.pick_error(hits))
        item = hits[0]
        data = assetlib.check_png(lib, item)              # 1 回だけ読んで確かめたバイト
        work = Path(tempfile.mkdtemp(prefix="gpm-assetlib-"))
        png = work / "item.png"
        with open(png, "xb") as out:                     # 確かめたバイトを一時フォルダに書いて、それを読む
            out.write(data)
        image.undo_group_start()
        try:
            layer = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, image, Gio.File.new_for_path(str(png)))
            layer.set_name(item.name)
            image.insert_layer(layer, None, 0)
            layer.set_offsets((image.get_width() - item.width) // 2, (image.get_height() - item.height) // 2)
        finally:
            image.undo_group_end()
        lines.insert(0, f"置きました：「{item.name}」（{item.width}×{item.height}、真ん中に新しいレイヤー）")
    except Exception as e:
        return fail(procedure, e)
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    return ret(procedure, lines, run_mode)


class AssetLib(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_ADD, PROC_PLACE]

    def do_create_procedure(self, name):
        if name == PROC_ADD:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, add, None)
            procedure.set_menu_label("素材ライブラリに登録...")
            procedure.add_menu_path("<Image>/File/GPM")           # ファイルを書くツールは「ファイル」
            procedure.set_documentation("選んだレイヤーを PNG にして、素材ライブラリのフォルダに登録します",
                                        "上書きしません。既定は見るだけ。ネットにはつながりません。", None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        elif name == PROC_PLACE:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, place, None)
            procedure.set_menu_label("素材ライブラリから置く...")
            procedure.add_menu_path("<Image>/Layer/GPM")          # レイヤーを足すツールは「レイヤー」
            procedure.set_documentation("素材ライブラリから名前かタグで探して、新しいレイヤーとして置きます",
                                        "既定は見るだけ。置く前に PNG の中身を確かめます。", None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                           Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        else:
            return None
        procedure.set_image_types("*")
        procedure.add_file_argument("library", "素材ライブラリのフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    False, None, GObject.ParamFlags.READWRITE)
        if name == PROC_ADD:
            procedure.add_string_argument("name", "素材の名前（空ならレイヤーの名前）", None, "", GObject.ParamFlags.READWRITE)
            procedure.add_string_argument("tags", "タグ（「,」で区切る）", None, "", GObject.ParamFlags.READWRITE)
        else:
            procedure.add_string_argument("query", "名前・タグ・ID（後ろの 8 けた）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "書かずに・置かずに、見るだけ", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.set_attribution("GPM", "GPM", "2026")
        return procedure


Gimp.main(AssetLib.__gtype__, sys.argv)
