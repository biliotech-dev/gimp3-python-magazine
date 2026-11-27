#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-2：ドロップレットを作る（アイコンに画像を落とすと、アクションの手順をかけて書き出す）

すること
- 3-1 で記録したアクション（.gpm-action.json）を、この GIMP に聞いて確かめてから、
  新しいフォルダ「名前-droplet」に、設定・アクション・入口（決まった中身の Python）・Linux の .desktop を作る
- 最初は試し運転（作るものの一覧を出すだけ）

セキュリティと決まり
- 落とされたファイルの名前は、コードにもシェルにも入れない。GIMP に渡すコードは決まった文字列（T06）
- .desktop の Exec は、Desktop Entry の決まりどおりに引用符と \\ を逃がす（T06）
- 書き出しは決めたフォルダの直下だけ。同じ名前は「 (2)」。元の画像は変えない（T04・T05）
- ネットにつながない。AI は使わない。このプラグイン自身は外部コマンドを呼ばない（呼ぶのはドロップレット）
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

import gpm_core
from gpm_core import action, droplet, gimp_io

PLUG_IN_PROC = "plug-in-gpm-droplet-make"
PLUG_IN_BINARY = "gpm-droplet"
FIELDS = ["droplet-folder", "droplet-name", "label", "action-file", "output-folder", "export", "quality",
          "gimp-path", "python-path", "dry-run"]


def read_action(path):
    if path is None:
        raise ValueError("アクションのファイルを選んでください")
    if path.is_symlink() or not path.is_file():
        raise ValueError("アクションのファイルが見つかりません（リンクは使えません）")
    if path.stat().st_size > action.MAX_BYTES:
        raise ValueError(f"アクションが大きすぎます（上限 {action.MAX_BYTES // 1024}KB）")
    return path.read_text(encoding="utf-8")


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ドロップレットを作る", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    folder = ""
    try:
        text = read_action(gimp_io.gfile_to_path(g("action-file")))
        act = action.load_text(text)
        steps = action.plan(act, list(Gimp.DrawableFilter.operation_get_available()), gimp_io.filter_pspecs)
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        base = gimp_io.gfile_to_path(g("droplet-folder"))
        if out_dir is None or base is None:
            raise ValueError("書き出すフォルダと、ドロップレットを作るフォルダを選んでください")
        cfg = droplet.make_config(g("droplet-name"), [g("gimp-path")], out_dir, g("export"), g("quality"))
        lines = [f"ドロップレット「{cfg['name']}」：手順 {len(steps)} 個（この GIMP で確かめました）"]
        lines += ["  " + s for s in action.describe(act)]
        lines.append(f"書き出し：{cfg['output']}（{cfg['export']}、同じ名前は「 (2)」）")
        if g("dry-run"):
            lines.append("試し運転です。ファイルは作っていません")
        else:
            target = droplet.write_droplet(base, cfg["name"], g("label") or cfg["name"], cfg["gimp"], out_dir, text,
                                           Path(gpm_core.__file__).parent, g("python-path"), cfg["export"],
                                           cfg["quality"])
            folder = target.name
            lines.append(f"「{folder}」を作りました。{cfg['name']}.desktop に画像を落とすと動きます（Linux）")
            lines.append("Windows・macOS の入口は README.txt を見てください（要実機確認）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, folder))
    return rv


class Droplet(Gimp.PlugIn):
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
        procedure.set_menu_label("ドロップレットを作る...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("アクションを、画像を落とすだけで動く入口（ドロップレット）にします",
                                    "新しいフォルダに作ります。開いている画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("droplet-folder", "ドロップレットを作る場所（フォルダ）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("droplet-name", "ドロップレットの名前（小文字・数字・-）", None, "my-droplet",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("label", "アイコンの下に出る名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("action-file", "アクションのファイル（.gpm-action.json）", None,
                                    Gimp.FileChooserAction.OPEN, False, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        for i, k in enumerate(droplet.EXPORTS):
            fmt.add(k, i, k.upper(), "")
        procedure.add_choice_argument("export", "書き出しの形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "JPEG の品質", None, 1, 100, 90, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("gimp-path", "GIMP の実行ファイル（絶対パス）", None, "/usr/bin/gimp",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("python-path", "Python の実行ファイル（絶対パス）", None, "/usr/bin/python3",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（作るものの一覧だけ）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("folder", "作ったフォルダの名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Droplet.__gtype__, sys.argv)
