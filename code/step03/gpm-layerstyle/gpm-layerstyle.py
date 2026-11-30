#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-13：レイヤースタイルのプリセット（Photoshop のレイヤースタイルの代わり）

すること
- 影・光彩・境界線・ベベルの組み合わせ（プリセット）を、1 回でレイヤーにかける
- 決まった 3 つのプリセットか、JSON のファイル（.gpm-style.json）から選ぶ
- レイヤーにかけたスタイルを、JSON のファイルに書いて、人に渡せるようにする
- フィルターは「あとから外せる形」で足す。文字レイヤーにもかけられ、文字を直しても効果はついてくる

決まり
- AI ではない。GIMP に入っているフィルター（gegl:dropshadow・gegl:bevel）だけを使う。外部ライブラリ・ネット・外部コマンドは使わない
- かける順番は ベベル → 境界線 → 光彩 → 影。値には上限がある（ファイルの値も、かける前に全部確かめる）
- 文字・リンク・ベクターのレイヤーは確定しない（文字は、確定すると直せなくなる。GIMP 3.2 ではどれもラスタライズが要る種類）
- ファイルは上書きしない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import export, gimp_io, layerstyle

PROC_APPLY = "plug-in-gpm-layerstyle"
PROC_SAVE = "plug-in-gpm-layerstyle-save"
PLUG_IN_BINARY = "gpm-layerstyle"
CHOICES = {k: p["name"] for k, p in layerstyle.BUILTIN.items()}
CHOICES["file"] = "ファイルから読む"
READ_KEYS = {"gegl:dropshadow": ("x", "y", "radius", "grow-radius", "opacity", "color"),
             "gegl:bevel": ("radius", "depth", "elevation", "azimuth")}


def one_layer(drawables):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer):
        raise ValueError("スタイルをかけるレイヤーを 1 つだけ選んでください")
    layer = drawables[0]
    if layer.is_group():
        raise ValueError("グループには使えません。中のレイヤーを選んでください")
    return layer


def remove_ours(layer):
    """前にかけた、このツールのスタイルだけを外す。ほかのフィルターは残す。"""
    n = 0
    for f in list(layer.get_filters()):
        if layerstyle.is_ours(f.get_name()):
            f.delete()
            n += 1
    return n


def load_preset(choice, gfile):
    if choice != "file":
        return layerstyle.BUILTIN[choice]
    path = gimp_io.gfile_to_path(gfile)
    if path is None:
        raise ValueError("スタイルのファイル（.gpm-style.json）を選んでください")
    if path.is_symlink() or not path.is_file():
        raise ValueError("スタイルのファイルが見つかりません（リンクは使えません）")
    if path.stat().st_size > layerstyle.MAX_BYTES:
        raise ValueError(f"スタイルのファイルが大きすぎます（上限 {layerstyle.MAX_BYTES // 1024}KB）")
    return layerstyle.load_text(path.read_text(encoding="utf-8"))


def apply(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤースタイルをかける", ["preset", "preset-file", "merge"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        layer = one_layer(drawables)
        preset = load_preset(g("preset"), g("preset-file"))      # かける前に、全部の値を確かめる
        steps = layerstyle.plan(preset)
        if g("merge") and isinstance(layer, Gimp.TextLayer):
            raise ValueError("文字レイヤーは確定できません（確定すると、あとから文字を直せなくなります）。"
                             "確定しないでかければ、文字を直しても効果はついてきます")
        if g("merge") and (isinstance(layer, Gimp.LinkLayer) or isinstance(layer, Gimp.VectorLayer)):
            raise ValueError("リンクレイヤーとベクターレイヤーは確定できません（GIMP 3.2 では、先にラスタライズが要る種類です）。"
                             "確定しないでかけてください")
        image.undo_group_start()
        try:
            removed = remove_ours(layer)                          # 重ねがけしない
            for name, op, props in steps:
                f = Gimp.DrawableFilter.new(layer, op, name)
                cfg = f.get_config()
                for key, value in props.items():
                    cfg.set_property(key, Gegl.Color.new(value) if key == "color" else value)   # 足す前に設定する
                layer.append_filter(f)                            # ベベル → 境界線 → 光彩 → 影 の順
            if g("merge"):
                layer.merge_filters()
        finally:
            image.undo_group_end()
        lines = [f"「{layer.get_name()}」に、スタイル「{preset['name']}」をかけました（{len(steps)} つ）"]
        if removed:
            lines.append(f"前にかけたスタイル {removed} つは外して、置きかえました")
        lines += layerstyle.describe(preset)
        lines.append(f"効果は、形の外へ最大 {layerstyle.reach(preset)} 画素まで広がります")
        lines.append("画素に確定しました" if g("merge") else "元の画素は変えていません（フィルターとして足しただけです）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def read_ours(layer):
    out = []
    for f in reversed(list(layer.get_filters())):                 # get_filters は上（あとでかけた方）から
        if not layerstyle.is_ours(f.get_name()):
            continue
        cfg = f.get_config()
        props = {}
        for key in READ_KEYS.get(f.get_operation_name(), ()):
            v = cfg.get_property(key)
            props[key] = layerstyle.linear_to_hex(tuple(v.get_rgba())[:3]) if key == "color" else v
        out.append((f.get_name(), props))
    return out


def save(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤースタイルを保存する", ["style-name", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        layer = one_layer(drawables)
        out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        preset = layerstyle.from_filters(g("style-name"), read_ours(layer))
        text = layerstyle.dump(preset)
        layerstyle.load_text(text)                                # 書く前に、自分で読み直せるかを確かめる
        target = export.reserve_output(out_dir, layerstyle.file_name(g("style-name")))
        try:
            target.write_text(text, encoding="utf-8")
        except Exception:
            export.release_output(target)
            raise
        lines = [f"スタイル「{preset['name']}」を {target.name} に書きました"] + layerstyle.describe(preset)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, target.name))
    return rv


class LayerStyle(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_APPLY, PROC_SAVE]

    def do_create_procedure(self, name):
        if name == PROC_APPLY:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, apply, None)
            procedure.set_menu_label("レイヤースタイルをかける...")
            procedure.set_documentation("影・光彩・境界線・ベベルの組み合わせを、1 回でレイヤーにかけます",
                                        "あとから外せるフィルターとして足します。もう一度かけると、前のスタイルを置きかえます。", None)
        elif name == PROC_SAVE:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, save, None)
            procedure.set_menu_label("レイヤースタイルを保存する...")
            procedure.set_documentation("レイヤーにかけたスタイルを、JSON のファイルに書きます", "上書きしません。", None)
        else:
            return None
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("RGB*")
        procedure.set_attribution("GPM", "GPM", "2026")
        if name == PROC_APPLY:
            choice = Gimp.Choice.new()
            for i, (k, label) in enumerate(CHOICES.items()):
                choice.add(k, i, label, "")
            procedure.add_choice_argument("preset", "プリセット", None, choice, "headline", GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("preset-file", "スタイルのファイル（「ファイルから読む」のとき）", None,
                                        Gimp.FileChooserAction.OPEN, False, None, GObject.ParamFlags.READWRITE)
            procedure.add_boolean_argument("merge", "画素に確定する", None, False, GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        else:
            procedure.add_string_argument("style-name", "スタイルの名前", None, "my-style", GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("output-folder", "書くフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_string_return_value("file", "書いたファイルの名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(LayerStyle.__gtype__, sys.argv)
