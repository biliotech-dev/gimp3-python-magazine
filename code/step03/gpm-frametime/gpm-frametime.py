#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-28：フレームの時間をまとめて決める（Photoshop のタイムラインのフレームの遅延時間の代わり）

すること
- いちばん上の段のレイヤーを、下から 1 枚目・2 枚目…のフレームとして、表示の時間（ms）をレイヤーの名前に書く
- 時間は 1 つ（全部同じ）か、フレームの数だけ（「500,100,100」）。前の重ね方は（replace）（combine）にそろえられる
- 前からある「(…ms)」「(replace)」「(combine)」は消して、GIMP が読む決まった形「名前 (100ms)(replace)」で書き直す
- 名前の中の「(2)」のような数字で始まるかっこは「［2］」にする（GIMP の書き出しが時間と取りちがえるため）
- 既定は「名前を変えずに、変わる名前を見るだけ」。GIF で時間が変わるフレームを知らせる

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 変えるのはレイヤーの名前だけ。全部を 1 回の「元に戻す」で戻せる
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import framedelay, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-frametime"
PLUG_IN_BINARY = "gpm-frametime"
FIELDS = ["delays", "disposal", "preview"]


def short(name):
    return safety.clean_text(name, "?")[:60]


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フレームの時間をまとめて決める", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layers = list(reversed(image.get_layers()))            # GIMP は、いちばん下のレイヤーを 1 枚目にする
        delays = framedelay.parse_delays(g("delays"), len(layers))
        rows = framedelay.plan([l.get_name() for l in layers], delays, g("disposal"))
        preview = g("preview")
        changed = [i for i, r in enumerate(rows) if r[0] != r[1]]
        if not preview and changed:
            image.undo_group_start()
            try:
                for i in changed:
                    layers[i].set_name(rows[i][1])
            finally:
                image.undo_group_end()
        if preview:
            head = f"{len(rows)} 枚のフレーム（まだ名前を変えていません。「見るだけ」をオフにすると変えます）"
        else:
            head = f"{len(rows)} 枚のフレームのうち、{len(changed)} 枚の名前を変えました（1 回の「元に戻す」で戻せます）"
        lines = [head]
        for i, (old, new, ms, note) in enumerate(rows, 1):
            mark = "→" if old != new else "＝"
            lines.append(f"{i} 枚目：「{short(old)}」{mark}「{short(new)}」" + (f"　※{note}" if note else ""))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:120]))
    else:
        Gimp.displays_flush()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class FrameTime(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("フレームの時間をまとめて決める...")
        procedure.add_menu_path("<Image>/Image/GPM")       # 画像（レイヤーの名前）を変えるツールは「画像」
        procedure.set_documentation("フレームアニメの各フレームの時間を、レイヤーの名前にまとめて書きます",
                                    "いちばん下のレイヤーが 1 枚目。既定は見るだけです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("delays", "時間（ms）。1 つか、1 枚目から順に「,」で区切って", None, "100",
                                      GObject.ParamFlags.READWRITE)
        disp = Gimp.Choice.new()
        disp.add("keep", 0, "今の指定のまま", "名前に書いてある（replace）（combine）を残す")
        disp.add("replace", 1, "背景に戻す（replace）", "見せたあと背景に戻す。1 枚ずつ入れかわる")
        disp.add("combine", 2, "前のフレームに重ねる（combine）", "前の絵が残る")
        procedure.add_choice_argument("disposal", "前のフレームとの重ね方", None, disp, "keep", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "名前を変えずに、変わる名前を見るだけ", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FrameTime.__gtype__, sys.argv)
