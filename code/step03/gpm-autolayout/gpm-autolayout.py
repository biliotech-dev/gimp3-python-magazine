#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-38：オートレイアウト（Figma のオートレイアウトの代わり。文字の長さに合わせて、帯やボタンを伸び縮みさせる）

すること
- レイヤーグループ（文字レイヤー 1 つと、帯のベクターレイヤー 1 つ）を、文字の長さに合わせて整える
- 帯は、基準（左の端・真ん中・右の端）を動かさずに伸び縮みし、文字は帯の中の決まった位置に動く
- 「高さをそろえる」なら、選んだまとまりの帯を、いちばん高いものにそろえる

決まり
- AI ではない。ネットにつながない。ファイルは読まない・書かない。画像は保存しない
- 帯はベクターレイヤーのまま（パスを角丸長方形に描き直す）。焼きこまない
- 内容か位置をロックしたもの、画像からはみ出すものは動かさず、理由を出す。既定は「見るだけ」
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import autolayout, gimp_io, safety, shapes
from gpm_core import text as ptext

PROC = "plug-in-gpm-autolayout"
PLUG_IN_BINARY = "gpm-autolayout"
FIELDS = ["scope", "pad_x", "pad_y", "anchor", "min_width", "radius", "same_height", "preview"]
PREFIX = "自動"
ANCHOR_TEXT = {"left": "左の端", "center": "真ん中", "right": "右の端"}


def name(l):
    return safety.clean_text(l.get_name())[:40]


def groups(image, drawables, scope):
    if scope == "named":
        out = []

        def walk(ls):
            for l in ls:
                if l.is_group():
                    if l.get_name().startswith(PREFIX):
                        out.append(l)
                    walk(l.get_children())
        walk(image.get_layers())
        return out
    out = []
    for d in drawables:
        g = d if isinstance(d, Gimp.Layer) and d.is_group() else d.get_parent()
        if g is not None and g.get_id() not in [x.get_id() for x in out]:
            out.append(g)
    return out


def parts(g):
    kids = list(g.get_children())
    texts = [k for k in kids if k.is_text_layer()]
    bands = [k for k in kids if k.is_vector_layer()]
    if len(kids) != 2 or len(texts) != 1 or len(bands) != 1:
        raise ValueError("中に文字レイヤー 1 つと、帯のベクターレイヤー 1 つだけを入れてください"
                         f"（いまは {len(kids)} 個：文字 {len(texts)}・ベクター {len(bands)}）")
    t, b = texts[0], bands[0]
    for l in (g, t, b):
        if l.get_lock_content() or l.get_lock_position():
            raise ValueError(f"「{name(l)}」は内容か位置をロックしているので、動かしません")
    if t.is_rasterized() or b.is_rasterized():
        raise ValueError("ラスタライズした文字か帯があるので、動かしません")
    return t, b


def measure(t):
    w, h = t.get_width(), t.get_height()
    buf = t.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "A u8", Gegl.AbyssPolicy.NONE)
    span = autolayout.ink_span(bytes(buf), w, h)
    if span is None:
        raise ValueError("文字のインクが見つかりません")
    return span, h


def box(l):
    _, x, y = l.get_offsets()
    return (x, y, l.get_width(), l.get_height())


def band_box(b):
    """帯のパスの外形（線の太さを入れない四角）。"""
    xs, ys = [], []
    path = b.get_path()
    for s in path.get_strokes():
        _, pts, _ = path.stroke_get_points(s)
        xs += pts[0::2]
        ys += pts[1::2]
    if not xs:
        raise ValueError("帯のパスが空です")
    x0, y0 = round(min(xs)), round(min(ys))
    return (x0, y0, round(max(xs)) - x0, round(max(ys)) - y0)


def redraw(b, bx, radius):
    path = b.get_path()
    for s in list(path.get_strokes()):
        path.remove_stroke(s)
    x, y, w, h = bx
    trips = shapes.rounded_rect((x, y, x + w, y + h), radius)
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, shapes.flatten(trips), True)
    b.refresh()


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "オートレイアウト", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        pad_x, pad_y, anchor, min_w = g("pad-x"), g("pad-y"), g("anchor"), g("min-width")
        autolayout.check_params(pad_x, pad_y, min_w, anchor)
        radius = shapes.check_int("角の丸み", g("radius"), 0, 50)
        targets = groups(image, list(drawables), g("scope"))
        if not targets:
            raise ValueError("整えるグループがありません（グループか、その中のレイヤーを選ぶか、"
                             f"名前が「{PREFIX}」で始まるグループを作ってください）")
        if len(targets) > autolayout.MAX_GROUPS:
            raise ValueError(f"グループが多すぎます（{len(targets)} 個。{autolayout.MAX_GROUPS} 個まで）")
        ok, skipped = [], []
        for grp in targets:
            try:
                t, b = parts(grp)
                text = autolayout.check_text(t.get_text() or ptext.strip_markup(t.get_markup() or ""))
                span, line_h = measure(t)
                ok.append((grp, t, b, span, line_h, text))
            except Exception as e:
                skipped.append(f"「{name(grp)}」：{gimp_io.short_error(e)}")
        height = autolayout.common_height([x[4] for x in ok], pad_y) if (ok and g("same-height")) else None
        plans = []
        for grp, t, b, span, line_h, text in ok:
            old = band_box(b)
            ink_w = span[1] - span[0]
            try:
                nb, (tx, ty) = autolayout.layout(old, ink_w, line_h, pad_x, pad_y, anchor, min_w, height)
            except autolayout.LayoutError as e:
                skipped.append(f"「{name(grp)}」：{e}")
                continue
            if autolayout.outside(nb, image.get_width(), image.get_height()):
                skipped.append(f"「{name(grp)}」：帯が画像からはみ出すので、動かしませんでした（{nb[0]},{nb[1]} から {nb[2]}×{nb[3]}）")
                continue
            plans.append((grp, t, b, old, nb, tx - span[0], ty, text))
        if not plans:
            raise ValueError("整えられるグループがありません。" + "。".join(skipped))
        head = (f"余白 左右 {pad_x}・上下 {pad_y}、基準：{ANCHOR_TEXT[anchor]}、角の丸み {radius}%"
                + (f"、いちばん小さい幅 {min_w}" if min_w else "") + ("、高さをそろえる" if height else ""))
        lines = []
        for grp, t, b, old, nb, tx, ty, text in plans:
            lines.append(f"「{name(grp)}」（{safety.clean_text(text)[:20]}）：帯 {old[2]}×{old[3]} → {nb[2]}×{nb[3]}、"
                         f"位置 {old[0]},{old[1]} → {nb[0]},{nb[1]}")
        if g("preview"):
            lines = ["まだ動かしていません（「見るだけ」をオフにすると、この一覧のとおりに動かします）", head] + lines
        else:
            image.undo_group_start()
            try:
                for grp, t, b, old, nb, tx, ty, text in plans:
                    redraw(b, nb, radius)
                    t.set_offsets(tx, ty)
            finally:
                image.undo_group_end()
            lines = [f"{len(plans)} 個のグループを整えました（帯はベクターレイヤーのまま。保存はしていません）", head] + lines
        lines += skipped
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class AutoLayout(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES
                                       | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("オートレイアウト（帯を文字に合わせる）...")
        procedure.add_menu_path("<Image>/Image/GPM")              # 開いている画像のレイヤーを動かすツールは「画像」
        procedure.set_documentation("グループの中の帯（ベクターレイヤー）を、文字レイヤーの長さに合わせて伸び縮みさせます",
                                    "既定は見るだけです。帯はベクターレイヤーのままです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        scope = Gimp.Choice.new()
        scope.add("selected", 0, "選んだグループ", "")
        scope.add("named", 1, f"名前が「{PREFIX}」で始まるグループ全部", "")
        procedure.add_choice_argument("scope", "整えるグループ", None, scope, "selected", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("pad-x", "左右の余白", None, 0, 200, 24, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("pad-y", "上下の余白", None, 0, 200, 12, GObject.ParamFlags.READWRITE)
        anchor = Gimp.Choice.new()
        anchor.add("left", 0, "左の端を動かさない", "")
        anchor.add("center", 1, "真ん中を動かさない", "")
        anchor.add("right", 2, "右の端を動かさない", "")
        procedure.add_choice_argument("anchor", "基準", None, anchor, "center", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("min-width", "いちばん小さい幅（0 なら決めない）", None, 0, 4000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("radius", "角の丸み（短い辺の %。50 で端が半円）", None, 0, 50, 50, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("same-height", "高さをそろえる", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "動かさずに、一覧だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(AutoLayout.__gtype__, sys.argv)
