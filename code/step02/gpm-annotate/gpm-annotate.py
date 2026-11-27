#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-1：スクリーンショットの注釈（番号の丸・矢印・枠・強調・隠す）

すること
- 番号の丸：選んだパスの点（アンカー）に、打った順で番号の丸を置く
- 矢印：選んだパスの線ごとに、最初の点から最後の点へ矢印を描く（途中の点は折れ目）
- 枠：選択範囲を囲む角丸の枠を描く
- まわりを暗く：選択範囲の外を、半透明の黒で暗くする（見やすくするだけ。隠すものではない）
- 蛍光ペン：選択範囲を、乗算で色を重ねる（黒い文字は黒のまま）
- 隠す：選択範囲を、不透明な色で塗る（書き出した画像でだけ隠れる。XCF には元の画素が残る）
- どれも、いちばん上の「GPM 注釈」グループの中に、新しいレイヤーとして足す

セキュリティと決まり
- 元のレイヤーの画素は変えない。選択範囲は、終わったら元に戻す
- 番号は 99 まで、矢印は 20 本まで。大きさ・太さは決まった範囲だけ（T03）
- 文字は、そのとき選ばれているフォントで書く。フォントは同梱しない
- 変更は、元に戻す（undo）の 1 回分にまとめる（画面で戻せるかは未検証）
- ファイルを書かない。ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import annotate, gimp_io, text as gtext

PLUG_IN_PROC = "plug-in-gpm-annotate"
PLUG_IN_BINARY = "gpm-annotate"
GROUP_NAME = "GPM 注釈"
KINDS = {
    "numbers": "番号の丸（パスの点に）",
    "arrows": "矢印（パスの線ごとに）",
    "frame": "枠（選択範囲を囲む）",
    "dim": "まわりを暗く（選択範囲の外）",
    "marker": "蛍光ペン（選択範囲に色を重ねる）",
    "cover": "隠す（選択範囲を不透明な色で塗る）",
}
NEEDS_PATH = ("numbers", "arrows")
DEFAULT_COLOR = "#D32F2F"


def rgb_of(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def hex_of(rgb):
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def annotation_group(img):
    """いちばん上の階層の「GPM 注釈」グループ。なければ、いちばん上に作る。"""
    for layer in img.get_layers():
        if layer.is_group() and layer.get_name() == GROUP_NAME:
            return layer
    group = Gimp.GroupLayer.new(img, GROUP_NAME)
    img.insert_layer(group, None, 0)
    group.set_mode(Gimp.LayerMode.PASS_THROUGH)    # 中の乗算（蛍光ペン）を、下の画面に効かせるため
    return group


def new_layer(img, group, name, mode=Gimp.LayerMode.NORMAL, opacity=100.0):
    layer = Gimp.Layer.new(img, name, img.get_width(), img.get_height(), Gimp.ImageType.RGBA_IMAGE,
                           opacity, mode)
    img.insert_layer(layer, group, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    return layer


def selected_path(img):
    paths = img.get_selected_paths()
    if not paths:
        raise ValueError("パスがありません。パスツールで点を打ってから動かしてください")
    return paths[0]


def selection_box(img):
    _, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    if not non_empty:
        raise ValueError("先に、注釈をつけるところを選択範囲で囲んでください")
    return x1, y1, x2 - x1, y2 - y1


def draw_numbers(img, group, path, color, diameter, start):
    pts = []
    for sid in path.get_strokes():
        _type, cps, _closed = path.stroke_get_points(sid)
        pts += annotate.anchors(cps)
    nums = annotate.numbers_for(len(pts), start)
    fill = rgb_of(color)
    ink = Gegl.Color.new(hex_of(annotate.text_color_for(fill)))
    font = Gimp.context_get_font()                 # いま選ばれているフォント。フォントは同梱しない
    circles = new_layer(img, group, f"番号の丸 {nums[0]}〜{nums[-1]}")
    placed = []
    for n, (x, y) in zip(nums, pts):
        x0, y0 = annotate.circle_box(x, y, diameter, img.get_width(), img.get_height())
        img.select_ellipse(Gimp.ChannelOps.REPLACE, x0, y0, diameter, diameter)
        circles.edit_fill(Gimp.FillType.FOREGROUND)
        text = Gimp.TextLayer.new(img, str(n), font, round(diameter * 0.55), Gimp.Unit.pixel())
        img.insert_layer(text, group, 0)
        text.set_color(ink)
        text.set_name(f"番号 {n}")
        tx = x0 + (diameter - text.get_width()) // 2
        ty = y0 + (diameter - text.get_height()) // 2
        text.set_offsets(tx, ty)
        placed.append((n, x0, y0))
    return placed


def draw_arrows(img, group, path, line_width):
    strokes = path.get_strokes()
    if len(strokes) > annotate.MAX_ARROWS:
        raise ValueError(f"矢印は {annotate.MAX_ARROWS} 本までです")
    layer = new_layer(img, group, "矢印")
    tmp = Gimp.Path.new(img, "gpm-矢印（作業用）")
    img.insert_path(tmp, None, 0)
    shapes = []
    try:
        for sid in strokes:
            _type, cps, _closed = path.stroke_get_points(sid)
            shaft, tri = annotate.arrow_shape(annotate.anchors(cps), line_width)
            flat = []
            for x, y in shaft:
                flat += [x, y, x, y, x, y]
            tmp.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, False)
            shapes.append(tri)
        Gimp.Selection.none(img)                   # 選択範囲があると、その中にしか描けないため
        Gimp.context_set_line_width(line_width)
        Gimp.context_set_line_cap_style(Gimp.CapStyle.BUTT)
        Gimp.context_set_line_join_style(Gimp.JoinStyle.ROUND)
        Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
        layer.edit_stroke_item(tmp)
        for tri in shapes:
            img.select_polygon(Gimp.ChannelOps.REPLACE, [v for p in tri for v in p])
            layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        img.remove_path(tmp)
    return shapes


def draw_frame(img, group, box, line_width):
    x, y, w, h = box
    r = annotate.frame_radius(w, h, line_width)
    layer = new_layer(img, group, "枠")
    img.select_round_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h, r, r)
    Gimp.context_set_line_width(line_width)
    Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
    layer.edit_stroke_selection()
    return layer


def draw_dim(img, group, saved, dim):
    layer = new_layer(img, group, f"まわりを暗く {dim}%（隠してはいない）", opacity=float(dim))
    Gimp.context_set_foreground(Gegl.Color.new("#000000"))
    layer.fill(Gimp.FillType.FOREGROUND)
    img.select_item(Gimp.ChannelOps.REPLACE, saved)
    layer.edit_clear()
    return layer


def draw_marker(img, group, saved):
    layer = new_layer(img, group, "蛍光ペン", mode=Gimp.LayerMode.MULTIPLY)
    img.select_item(Gimp.ChannelOps.REPLACE, saved)
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    return layer


def draw_cover(img, group, saved):
    layer = new_layer(img, group, "隠す（XCF には元の画素が残る）")
    img.select_item(Gimp.ChannelOps.REPLACE, saved)
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    return layer


def annotate_image(img, kind, color, diameter, line_width, start, dim):
    if kind not in KINDS:
        raise ValueError("注釈の種類は、表にあるものだけです")
    gtext.check_color(color)
    annotate.check_style(diameter, line_width, start, dim)
    gimp_io.check_image_size(img.get_width(), img.get_height())
    path = selected_path(img) if kind in NEEDS_PATH else None
    box = None if kind in NEEDS_PATH else selection_box(img)
    saved = Gimp.Selection.save(img)              # 今の選択範囲を、作業用のチャンネルに控える
    saved.set_name("gpm-選択範囲の控え（作業用）")
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(color))
        Gimp.context_set_antialias(True)
        had_group = any(l.is_group() and l.get_name() == GROUP_NAME for l in img.get_layers())
        group = annotation_group(img)
        kept = set(c.get_id() for c in group.get_children())
        try:
            result = draw(img, group, kind, path, box, saved, color, diameter, line_width, start, dim)
        except Exception:
            for c in group.get_children():          # 途中で失敗したら、足しかけたレイヤーを消す
                if c.get_id() not in kept:
                    img.remove_layer(c)
            if not had_group:
                img.remove_layer(group)
            raise
    finally:
        Gimp.context_pop()
        img.select_item(Gimp.ChannelOps.REPLACE, saved)    # 選択範囲を元に戻す
        img.remove_channel(saved)
    return result


def draw(img, group, kind, path, box, saved, color, diameter, line_width, start, dim):
    if kind == "numbers":
        return draw_numbers(img, group, path, color, diameter, start)
    if kind == "arrows":
        return draw_arrows(img, group, path, line_width)
    if kind == "frame":
        return draw_frame(img, group, box, line_width)
    if kind == "dim":
        return draw_dim(img, group, saved, dim)
    if kind == "marker":
        return draw_marker(img, group, saved)
    return draw_cover(img, group, saved)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "注釈",
                                   ["kind", "color", "diameter", "line-width", "start", "dim"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    kind = config.get_property("kind")
    image.undo_group_start()
    try:
        result = annotate_image(image, kind, config.get_property("color"), config.get_property("diameter"),
                                config.get_property("line-width"), config.get_property("start"),
                                config.get_property("dim"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    finally:
        image.undo_group_end()
    Gimp.displays_flush()
    count = len(result) if isinstance(result, list) else 1
    note = ""
    if kind == "dim":
        note = "。暗くしただけで、隠してはいません"
    elif kind == "cover":
        note = "。XCF には元の画素が残ります。渡すときは書き出した画像を確かめてください"
    Gimp.message(f"「{KINDS[kind]}」を {count} 個、「{GROUP_NAME}」に足しました{note}")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, count))
    return rv


class Annotate(Gimp.PlugIn):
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
        procedure.set_menu_label("注釈...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("番号の丸・矢印・枠・強調・隠す を、新しいレイヤーとして足します",
                                    "番号と矢印は、選んだパスの点を使います。枠・強調・隠すは、選択範囲を使います。"
                                    "元のレイヤーの画素は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        kind = Gimp.Choice.new()
        for i, (kid, label) in enumerate(KINDS.items()):
            kind.add(kid, i, label, "")
        procedure.add_choice_argument("kind", "注釈の種類", None, kind, "numbers", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("color", "色（#RRGGBB）", None, DEFAULT_COLOR, GObject.ParamFlags.READWRITE)
        lo, hi, d = annotate.DIAMETER
        procedure.add_int_argument("diameter", "番号の丸の直径（px）", None, lo, hi, d, GObject.ParamFlags.READWRITE)
        lo, hi, d = annotate.LINE_WIDTH
        procedure.add_int_argument("line-width", "線の太さ（px。矢印・枠）", None, lo, hi, d,
                                   GObject.ParamFlags.READWRITE)
        lo, hi, d = annotate.START
        procedure.add_int_argument("start", "最初の番号", None, lo, hi, d, GObject.ParamFlags.READWRITE)
        lo, hi, d = annotate.DIM
        procedure.add_int_argument("dim", "まわりを暗くする濃さ（%）", None, lo, hi, d, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "足した注釈の数", None, 0, GLib.MAXINT, 0,
                                       GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Annotate.__gtype__, sys.argv)
