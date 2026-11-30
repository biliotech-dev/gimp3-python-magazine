#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-22：枠に合わせた文字（Photoshop の Dynamic Text の代わり）

すること
- 選んだ文字レイヤーの文字を、選択範囲の四角（枠）にちょうど収まる大きさで折り返して、新しい文字レイヤーにする
- 折り返しは自分でする（日本語は 1 文字ずつ、英語は単語ずつ、行の頭に「、。」」を置かない）
- 大きさは二分探索。収まるかどうかは、作業用の本物の文字レイヤーで確かめる
- 元の文字レイヤーは変えない（目のマークだけ外せる）。選択範囲も変えない

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンド・ファイルは使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, safety, text, textfit

PLUG_IN_PROC = "plug-in-gpm-fittext"
PLUG_IN_BINARY = "gpm-fittext"
FIELDS = ["max-size", "min-size", "align", "kinsoku", "hide-original"]


def source_text(layer):
    s = layer.get_text()
    if s is None:
        s = text.strip_markup(layer.get_markup() or "")
    return textfit.check_text(s)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "枠に合わせた文字", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.TextLayer):
            raise ValueError("枠に合わせたい文字レイヤーを 1 つだけ選んでください")
        src = drawables[0]
        ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
        if not nonempty:
            raise ValueError("枠にする四角を、選択範囲で作ってください")
        bw, bh = textfit.check_box(x2 - x1, y2 - y1)
        lo, hi = textfit.check_sizes(g("min-size"), g("max-size"))
        words = source_text(src)
        font, color = src.get_font(), src.get_color()
        kinsoku = g("kinsoku")
        tried = {}
        image.undo_group_start()
        tmp = None
        try:
            tmp = Gimp.TextLayer.new(image, "-", font, float(hi), Gimp.Unit.pixel())   # 収まるかを確かめる作業用
            image.insert_layer(tmp, None, 0)

            def fits(size):
                width = lambda s: Gimp.text_get_extents_font(s, float(size), font)[1] if s else 0   # 行ごとにまとめて測る
                lines, broke = textfit.wrap(words, bw, width, kinsoku)
                tmp.set_font_size(float(size), Gimp.Unit.pixel())
                tmp.set_text("\n".join(lines))
                tried[size] = (lines, broke)
                return tmp.get_width() <= bw and tmp.get_height() <= bh      # 本物の文字レイヤーの大きさで決める

            size, tries = textfit.search(fits, lo, hi)
            image.remove_layer(tmp)
            tmp = None
            if size is None:
                raise ValueError(f"いちばん小さい {lo}px でも、枠 {bw}×{bh} に収まりません")
            lines, broke = tried[size]
            name = safety.clean_text(src.get_name(), "?")[:40]
            out = Gimp.TextLayer.new(image, "\n".join(lines), font, float(size), Gimp.Unit.pixel())
            out.set_name(f"{name}（枠に合わせた）")
            image.insert_layer(out, src.get_parent(), image.get_item_position(src))   # 文字レイヤーのすぐ上
            out.set_color(color)                                     # 色は insert_layer のあとで
            center = g("align") == "center"
            out.set_justification(Gimp.TextJustification.CENTER if center else Gimp.TextJustification.LEFT)
            dx = (bw - out.get_width()) // 2 if center else 0
            out.set_offsets(x1 + dx, y1 + (bh - out.get_height()) // 2)
            if g("hide-original"):
                src.set_visible(False)
        finally:
            if tmp is not None:
                image.remove_layer(tmp)
            image.undo_group_end()
        result = [f"「{name}」を、{textfit.describe(size, lines, (bw, bh))}",
                  f"試した大きさ：{tries} 回（{lo}〜{hi}px）"]
        if broke:
            result.append("枠より長い単語があったので、単語の途中で切りました")
        result.append("元の文字レイヤーは、目のマークを外しただけです" if g("hide-original")
                      else "元の文字レイヤーは、そのまま残しています")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(result))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, result))
    return rv


class FitText(Gimp.PlugIn):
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
        procedure.set_menu_label("枠に合わせた文字...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("文字レイヤーの文字を、選択範囲の四角に収まる大きさで折り返して、上に新しい文字レイヤーを足します",
                                    "元の文字レイヤーと選択範囲は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("max-size", "いちばん大きい文字（px）", None, textfit.MIN_SIZE, textfit.MAX_SIZE, 200,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("min-size", "いちばん小さい文字（px）", None, textfit.MIN_SIZE, textfit.MAX_SIZE, 8,
                                   GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        choice.add("center", 0, "中央", "")
        choice.add("left", 1, "左", "")
        procedure.add_choice_argument("align", "そろえ方", None, choice, "center", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("kinsoku", "行の頭に「、。」」を置かない", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("hide-original", "元の文字レイヤーの目のマークを外す", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FitText.__gtype__, sys.argv)
