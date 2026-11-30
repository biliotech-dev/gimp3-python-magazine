#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-1：アクション（フィルターの手順）を記録して、別の画像で再生する

すること
- 記録：選んだレイヤーに「あとから直せる形」で残っているフィルターを、かけた順に読み、
  名前・設定の値・不透明度を JSON のファイル（○○.gpm-action.json）に書く（上書きしない）
- 再生：そのファイルを読み、全部の手順を先に確かめてから、画像の複製の同じレイヤーに、
  同じ順でかける（開いている画像は変えない）

セキュリティと決まり
- 読むのは JSON だけ（eval・pickle なし）。大きさ 64KB・手順 30 個までなど上限あり
- フィルターの名前・設定の名前・型・範囲・選択肢は、再生する GIMP に聞いて確かめ、1 つでもだめなら何もかけない
- 設定したあとで読み戻し、入れた値と同じかを確かめる
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject

from gpm_core import action, export, gimp_io

PROC_RECORD = "plug-in-gpm-action-record"
PROC_PLAY = "plug-in-gpm-action-play"
PLUG_IN_BINARY = "gpm-action"
MODES = {"append": "あとから直せる形で足す", "merge": "レイヤーに焼きこむ"}


def one_layer(image, drawables):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer):
        raise ValueError("レイヤーを 1 つだけ選んでください")
    layer = drawables[0]
    if layer.get_parent() is not None:
        raise ValueError("いちばん上の階層のレイヤーを選んでください（グループの中のレイヤーは、まだ扱いません）")
    return layer


def read_filter(f):
    """1 つのフィルターを読み、（手順, 記録しなかった設定）を返す。"""
    op = f.get_operation_name()
    descs = gimp_io.filter_pspecs(op)
    cfg = f.get_config()
    read = {}
    for d in descs:
        v = cfg.get_property(d["name"])
        read[d["name"]] = tuple(v.get_rgba()) if d["type"] == "color" else v
    return action.record_step(op, f.get_name() or op, f.get_opacity(), descs, read)


def record(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "アクションを記録する", ["action-name", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        layer = one_layer(image, drawables)
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        if out_dir is None:
            raise ValueError("アクションを書くフォルダを選んでください")
        out_dir = export.check_out_dir(out_dir)
        steps, notes = [], []
        for f in action.play_order(layer.get_filters()):
            if not f.get_visible():
                notes.append(f"「{f.get_name()}」は隠してあるので、記録しませんでした")
                continue
            if f.get_blend_mode() != Gimp.LayerMode.REPLACE:
                notes.append(f"「{f.get_name()}」はかけかた（モード）を変えてあるので、記録しませんでした")
                continue
            step, skipped = read_filter(f)
            if skipped:
                notes.append(f"「{step['title']}」の {'・'.join(skipped)} は、このツールでは記録できない型なので、最初の値のままになります")
            steps.append(step)
        act = action.make_action(g("action-name"), steps)
        text = action.dump(act)
        action.load_text(text)          # 書く前に、自分で読み直せるかを確かめる
        target = export.reserve_output(out_dir, action.file_name(act["name"]))
        try:
            target.write_text(text, encoding="utf-8")
        except Exception:
            export.release_output(target)
            raise
        lines = action.describe(act) + notes + [f"{target.name} に書きました"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, target.name))
    rv.insert(3, GObject.Value(GObject.TYPE_STRING, text))
    return rv


def play(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "アクションを再生する", ["action-file", "apply-mode"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    dup = None
    try:
        layer = one_layer(image, drawables)
        index = image.get_layers().index(layer)
        path = gimp_io.gfile_to_path(g("action-file"))
        if path is None:
            raise ValueError("アクションのファイルを選んでください")
        if path.is_symlink() or not path.is_file():
            raise ValueError("アクションのファイルが見つかりません（リンクは使えません）")
        if path.stat().st_size > action.MAX_BYTES:
            raise ValueError(f"アクションが大きすぎます（上限 {action.MAX_BYTES // 1024}KB）")
        act = action.load_text(path.read_text(encoding="utf-8"))
        steps = action.plan(act, list(Gimp.DrawableFilter.operation_get_available()), gimp_io.filter_pspecs)
        mode = g("apply-mode")
        dup = image.duplicate()
        gimp_io.apply_filter_steps(dup.get_layers()[index], steps, mode)
        if run_mode == Gimp.RunMode.INTERACTIVE:
            Gimp.Display.new(dup)
        lines = action.describe(act) + [f"画像の複製に、{len(steps)} 個の手順を「{MODES[mode]}」でかけました（開いている画像は変えていません）"]
    except Exception as e:
        if dup is not None:
            dup.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, dup))
    return rv


class Action(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_RECORD, PROC_PLAY]

    def do_create_procedure(self, name):
        if name == PROC_RECORD:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, record, None)
            procedure.set_menu_label("アクションを記録する...")
            procedure.add_menu_path("<Image>/File/GPM")
            procedure.set_documentation("選んだレイヤーに残っているフィルターを、かけた順に JSON のファイルに書きます",
                                        "上書きしません。開いている画像は変えません。", None)
        elif name == PROC_PLAY:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, play, None)
            procedure.set_menu_label("アクションを再生する...")
            procedure.add_menu_path("<Image>/Image/GPM")
            procedure.set_documentation("アクションのファイルを読み、全部の手順を確かめてから、画像の複製にかけます",
                                        "開いている画像は変えません。", None)
        else:
            return None
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("*")
        procedure.set_attribution("GPM", "GPM", "2026")
        if name == PROC_RECORD:
            procedure.add_string_argument("action-name", "アクションの名前", None, "my-action",
                                          GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("output-folder", "アクションを書くフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_string_return_value("file", "書いたファイルの名前", None, "", GObject.ParamFlags.READWRITE)
            procedure.add_string_return_value("json", "書いた中身", None, "", GObject.ParamFlags.READWRITE)
        else:
            procedure.add_file_argument("action-file", "アクションのファイル（.gpm-action.json）", None,
                                        Gimp.FileChooserAction.OPEN, False, None, GObject.ParamFlags.READWRITE)
            mode = Gimp.Choice.new()
            for i, k in enumerate(MODES):
                mode.add(k, i, MODES[k], "")
            procedure.add_choice_argument("apply-mode", "かけかた", None, mode, "append", GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_image_return_value("image", "手順をかけた複製", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Action.__gtype__, sys.argv)
