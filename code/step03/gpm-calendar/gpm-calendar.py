#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-59：祝日入りの月のカレンダー（和暦も）を作る

すること
- 選んだ年と月（または 1 年の 12 か月）の、月のカレンダーの画像（1600×1200）を作る
- 祝日・振替休日・国民の休日と日曜は赤、土曜は青。祝日の名前を日にちの下に書く。見出しに和暦を書く
- 最初は「見るだけ」。「作って書き出す」にすると、保存先のフォルダの直下に calendar-2026-09.png の名前で書く（上書きしない）

セキュリティと決まり
- 祝日は、法律の決まりから Python だけで計算する。外のライブラリ（jpholiday など）は入れない（T02）
- 扱う年は、内閣府の祝日の一覧がある 2019〜2027 年だけ（春分の日・秋分の日を当てずっぽうにしない）
- 同じ名前があれば別の名前にする。開いている画像は使わない・変えない（T05）
- PNG には Exif・XMP・文字の情報を入れない。ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys
from datetime import date

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, jpcal as J, text, textfit
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-calendar"
PLUG_IN_BINARY = "gpm-calendar"
FIELDS = ["year", "month", "span", "week-start", "font", "output-folder", "mode"]
FONT = "Noto Sans CJK JP Bold"
W, H, MARGIN = 1600, 1200, 60
GRID_TOP = 260
COLORS = {"holiday": "#C53D43", "sun": "#C53D43", "sat": "#1F5FA8", "week": "#333333"}
NAME_SIZES = (22, 18, 16)


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise J.CalendarError(f"書体「{name}」が見つかりません")
    return font


def put(img, s, font, size, color, x, y):
    t = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def kind(d, wd, hol):
    """日にちの色の種類。祝日・休日がいちばん先。"""
    if d in hol:
        return "holiday"
    return {6: "sun", 5: "sat"}.get(wd, "week")


def name_lines(name, font, width):
    """祝日の名前を、セルの幅に 2 行までで入れる。（大きさ, 行）。"""
    for size in NAME_SIZES:
        lines, broke = textfit.wrap(name, width, lambda t: Gimp.text_get_extents_font(t, float(size), font)[1])
        if len(lines) <= 2 and all(Gimp.text_get_extents_font(l, float(size), font)[1] <= width for l in lines):
            return size, lines
    raise J.CalendarError(f"祝日の名前が長すぎて、セルに入りません：{name}")


def draw(y, m, start, font):
    hol = J.holidays(y)
    grid = J.weeks(y, m, start)
    order = [6, 0, 1, 2, 3, 4, 5] if start == "sun" else list(range(7))
    cw, rh = (W - 2 * MARGIN) // 7, (H - GRID_TOP - MARGIN) // len(grid)
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    gimp_io.add_rect_layer(img, None, "地", 0, 0, W, H, "#FFFFFF")
    put(img, J.title(y, m), font, 56, "#333333", MARGIN, 60)
    for i, wd in enumerate(order):
        put(img, J.WEEK_NAMES[wd], font, 32, COLORS[{6: "sun", 5: "sat"}.get(wd, "week")], MARGIN + i * cw + 16, GRID_TOP - 56)
    for r in range(len(grid) + 1):                       # 横の線と縦の線
        gimp_io.add_rect_layer(img, None, "線", MARGIN, GRID_TOP + r * rh, cw * 7, 2, "#BBBBBB")
    for c in range(8):
        gimp_io.add_rect_layer(img, None, "線", MARGIN + c * cw, GRID_TOP, 2, rh * len(grid), "#BBBBBB")
    texts = []
    for r, week in enumerate(grid):
        for c, day in enumerate(week):
            if not day:
                continue
            x, top = MARGIN + c * cw + 14, GRID_TOP + r * rh + 8
            d = date(y, m, day)
            k = kind(d, order[c], hol)
            texts.append((put(img, str(day), font, 48, COLORS[k], x, top), c))
            if d in hol:
                size, lines = name_lines(hol[d], font, cw - 28)
                for i, line in enumerate(lines):
                    texts.append((put(img, line, font, size, COLORS[k], x, top + 66 + i * round(size * 1.3)), c))
    for t, c in texts:                                   # 本当の大きさで、セルからはみ出していないか確かめる
        right = MARGIN + (c + 1) * cw
        if t.get_offsets()[1] + t.get_width() > right:
            img.delete()
            raise J.CalendarError(f"文字がセルからはみ出しました：{t.get_text()}")
    img.flatten()
    return img


def make(year, month, span, start, font_name, out_dir, mode):
    if mode not in J.MODES:
        raise J.CalendarError("することの選び方がちがいます")
    todo = J.months(year, month, span)
    J.weeks(year, month, start)
    font = get_font(font_name)
    out = [J.describe(y, m) for y, m in todo]
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise J.CalendarError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    written = []
    for y, m in todo:
        img = draw(y, m, start, font)
        target = export.reserve_output(dst, J.file_name(y, m))
        try:
            gimp_io.export_image(img, target, "png")
        except Exception:
            export.release_output(target)
            raise
        finally:
            img.delete()
        written.append(target)
    return written, out + [f"→ {t.name}" for t in written]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "カレンダー", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(g("year"), g("month"), g("span"), g("week-start"), g("font"),
                            gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Calendar(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("祝日入りカレンダー（和暦つき）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("月のカレンダーの画像を、祝日と和暦つきで作ります",
                                    "最初は見るだけです。書き出すときは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_int_argument("year", "年（西暦）", None, J.YEARS[0], J.YEARS[1], 2026, rw)
        procedure.add_int_argument("month", "月", None, 1, 12, 1, rw)
        span = Gimp.Choice.new()
        for i, (k, label) in enumerate(J.SPANS.items()):
            span.add(k, i, label, "")
        procedure.add_choice_argument("span", "作る長さ", None, span, "month", rw)
        start = Gimp.Choice.new()
        for i, (k, label) in enumerate(J.STARTS.items()):
            start.add(k, i, label, "")
        procedure.add_choice_argument("week-start", "週のはじまり", None, start, "sun", rw)
        procedure.add_string_argument("font", "書体", None, FONT, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(J.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出した枚数", None, 0, 12, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Calendar.__gtype__, sys.argv)
