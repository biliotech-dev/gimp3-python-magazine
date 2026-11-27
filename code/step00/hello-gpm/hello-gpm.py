#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ0-3：はじめてのHelloプラグイン（GIMP 3.2）

画像に「こんにちは」の文字レイヤーを1枚足すだけのプラグインです。

セキュリティの方針（この回の分）
- ファイルを読まない・書かない。ネットにもつながない。
- 外部コマンドを呼ばない（subprocess を使わない）。
- 入力された文字は、長さを制限してから使う。
- eval / exec / pickle を使わない。
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp
from gi.repository import GLib
from gi.repository import GObject

PLUG_IN_PROC = "plug-in-gpm-hello"
PLUG_IN_BINARY = "hello-gpm"
MAX_TEXT_LENGTH = 100      # 文字数の上限（巨大な入力で固まらないように）
DEFAULT_TEXT = "こんにちは、GIMP！"


def clean_text(text):
    """入力された文字を安全な形にそろえる。"""
    if text is None:
        return DEFAULT_TEXT
    # 改行・タブ以外の制御文字を取り除く
    text = "".join(ch for ch in text if ch in "\n\t" or ch.isprintable())
    text = text.strip()[:MAX_TEXT_LENGTH]
    return text or DEFAULT_TEXT


def hello_run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        gi.require_version('GimpUi', '3.0')
        from gi.repository import GimpUi
        GimpUi.init(PLUG_IN_BINARY)
        dialog = GimpUi.ProcedureDialog.new(procedure, config, "Hello（はじめてのプラグイン）")
        dialog.fill(["text", "font-size"])
        if not dialog.run():
            dialog.destroy()
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
        dialog.destroy()

    text = clean_text(config.get_property("text"))
    size = config.get_property("font-size")
    font = Gimp.context_get_font()

    image.undo_group_start()
    try:
        layer = Gimp.TextLayer.new(image, text, font, size, Gimp.Unit.pixel())
        layer.set_name("Hello")
        image.insert_layer(layer, None, 0)
    finally:
        image.undo_group_end()

    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class HelloGpm(Gimp.PlugIn):
    def do_set_i18n(self, name):
        # 翻訳ファイルはまだ用意しないので、翻訳の仕組みを止める
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name,
                                            Gimp.PDBProcType.PLUGIN,
                                            hello_run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("_Hello（はじめてのプラグイン）...")
        procedure.add_menu_path("<Image>/Filters/GPM")
        procedure.set_documentation("画像に文字レイヤーを1枚足します",
                                    "ステップ0の練習用。ファイルやネットには触れません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("text", "文字", None, DEFAULT_TEXT,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("font-size", "文字の大きさ(px)", None,
                                   8, 400, 48, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(HelloGpm.__gtype__, sys.argv)
