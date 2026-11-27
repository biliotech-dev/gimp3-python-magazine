#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-15：アートボード（Photoshop のアートボードの代わり）

すること
- いちばん上の段のレイヤーグループ 1 つを、アートボード 1 枚として扱う
- アートボードを足す：決まった大きさの白い台紙を入れたグループを、いまあるものの右に足す
- アートボードを書き出す：グループごとに、台紙の四角で切って、1 枚ずつ書き出す。開いている画像は変えない

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 四角は台紙（グループのいちばん下のレイヤー）で決める。はみ出したものは切る
- 書き出すのは、そのグループだけ。となりのアートボードは消してから切る
- ファイルの名前はグループの名前から作るが、フォルダの区切りと「..」は使わない。上書きしない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import artboard, export, gimp_io

ADD_PROC = "plug-in-gpm-artboard-add"
EXPORT_PROC = "plug-in-gpm-artboard-export"
PLUG_IN_BINARY = "gpm-artboard"
FORMATS = {"png": "PNG", "jpeg": "JPEG"}


def frame_of(group):
    """グループのいちばん下の、ふつうのレイヤー（台紙）の四角。"""
    kids = group.get_children()
    if not kids or kids[-1].is_group():
        return None
    base = kids[-1]
    _ok, x, y = base.get_offsets()
    return x, y, base.get_width(), base.get_height()


def boards_of(image):
    """いちばん上の段の、見えているグループ。見えていないグループは飛ばす（名前を返す）。"""
    found, hidden = [], []
    for item in image.get_layers():
        if not item.is_group():
            continue
        if not item.get_visible():
            hidden.append(item.get_name())
            continue
        found.append((item, artboard.make_board(item.get_name(), frame_of(item))))
    artboard.check_count(len(found))
    found.sort(key=lambda gb: (gb[1].y, gb[1].x))      # 左上から順に
    return found, hidden


def export_one(image, index, board, target, fmt):
    dup = image.duplicate()
    try:
        tops = dup.get_layers()
        keep = tops[index]
        for item in tops:
            if item != keep:
                dup.remove_layer(item)                 # となりのアートボードは消す（隠すだけにしない）
        dup.resize(board.w, board.h, -board.x, -board.y)   # 台紙の四角でキャンバスを切る
        if fmt == "jpeg":
            gimp_io.flatten_onto(dup, "#FFFFFF")
        else:
            dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        gimp_io.export_image(dup, target, fmt)
    finally:
        dup.delete()


def run_export(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "アートボードを書き出す", ["output-folder", "format"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    made = []
    try:
        dst = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        found, hidden = boards_of(image)               # 1 枚目の前に、全部を確かめる
        fmt = g("format")
        tops = image.get_layers()
        lines = [f"アートボード {len(found)} 枚を書き出します"]
        for i, (group, board) in enumerate(found):
            gimp_io.progress(i, len(found), board.name)
            target = export.reserve_output(dst, artboard.file_stem(board.name) + export.FORMAT_EXT[fmt])
            try:
                export_one(image, tops.index(group), board, target, fmt)
            except Exception:
                export.release_output(target)
                raise
            made.append(target.name)
            lines.append(f"  ○ {artboard.describe(board)} → {target.name}")
        for nm in hidden:
            lines.append(f"  × {nm}：見えていないグループなので、書き出しませんでした")
        for a, b in artboard.overlaps([b for _g, b in found]):
            lines.append(f"  △ {a} と {b} が重なっています（書き出しは別々です）")
        lines.append(f"書き出し {len(made)} 枚。開いている画像は変えていません")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, len(made)))
    return rv


def run_add(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "アートボードを足す", ["preset", "board-name"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        label, w, h = artboard.PRESETS[g("preset")]
        name = (g("board-name") or "").strip() or label
        boards = []
        for item in image.get_layers():
            if item.is_group():
                frame = frame_of(item)
                if frame is not None:
                    boards.append(artboard.Board(item.get_name(), *frame))
        artboard.check_count(len(boards) + 1)
        x, y = artboard.next_slot(boards)
        image.undo_group_start()
        try:
            group = Gimp.GroupLayer.new(image, name)
            image.insert_layer(group, None, 0)
            gimp_io.add_rect_layer(image, group, "台紙", x, y, w, h, "#FFFFFF")
            cx, cy, cw, ch = artboard.canvas_for(boards + [artboard.Board(name, x, y, w, h)])
            cx, cy = min(cx, 0), min(cy, 0)
            cw = max(cw, image.get_width() - cx, x + w - cx)
            ch = max(ch, image.get_height() - cy, y + h - cy)
            if (cw, ch) != (image.get_width(), image.get_height()) or (cx, cy) != (0, 0):
                image.resize(cw, ch, -cx, -cy)                  # 新しい台紙が入るように、キャンバスを広げる
        finally:
            image.undo_group_end()
        line = f"アートボード「{name}」（{w}×{h}、位置 {x},{y}）を足しました"
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, [line]))
    return rv


class Artboard(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [ADD_PROC, EXPORT_PROC]

    def do_create_procedure(self, name):
        if name == EXPORT_PROC:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_export, None)
            procedure.set_menu_label("アートボードを書き出す...")
            procedure.set_documentation("いちばん上の段のグループを 1 枚ずつ、台紙の四角で切って書き出します",
                                        "開いている画像は変えません。上書きしません。", None)
            procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
            fmt = Gimp.Choice.new()
            for i, (k, label) in enumerate(FORMATS.items()):
                fmt.add(k, i, label, "")
            procedure.add_choice_argument("format", "書き出す形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_int_return_value("count", "書き出した枚数", None, 0, 100000, 0, GObject.ParamFlags.READWRITE)
        elif name == ADD_PROC:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run_add, None)
            procedure.set_menu_label("アートボードを足す...")
            procedure.set_documentation("白い台紙を入れたレイヤーグループを、いまあるアートボードの右に足します",
                                        "キャンバスが足りなければ広げます。", None)
            pre = Gimp.Choice.new()
            for i, (k, (label, _w, _h)) in enumerate(artboard.PRESETS.items()):
                pre.add(k, i, label, "")
            procedure.add_choice_argument("preset", "大きさ", None, pre, "square", GObject.ParamFlags.READWRITE)
            procedure.add_string_argument("board-name", "名前（空なら大きさの名前）", None, "", GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        else:
            return None
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_image_types("*")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_attribution("GPM", "GPM", "2026")
        return procedure


Gimp.main(Artboard.__gtype__, sys.argv)
