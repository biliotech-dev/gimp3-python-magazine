#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-27：レイヤーから CSS を書き出す（Photoshop の「CSS をコピー」の代わり）

すること
- 見えているレイヤー（または選んだレイヤー）の位置・大きさ・不透明度を、CSS の position・left・top・width・height にする
- 文字レイヤーは、フォント・大きさ（px）・色・字間・そろえ方も書く。1 色で塗っただけのレイヤーは background-color を書く
- グループは親の div にし、中のレイヤーの left・top はグループからの位置にする（Photoshop と同じ）
- 既定は「書き出さずに、CSS を見るだけ」。オフにすると、選んだフォルダに「名前.css」を書く（上書きしない）

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 開いている画像は変えない。値は、このツールが作った形だけを書く
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import cssgen, export, gimp_io, layerstyle, textstyle

PLUG_IN_PROC = "plug-in-gpm-css"
PLUG_IN_BINARY = "gpm-css"
FIELDS = ["scope", "preview", "output-folder"]
MAX_READ = 4_000_000                         # 1 色かどうかを調べるのは、この画素数まで
JUST = {Gimp.TextJustification.LEFT: "left", Gimp.TextJustification.RIGHT: "right",
        Gimp.TextJustification.CENTER: "center", Gimp.TextJustification.FILL: "fill"}


def solid_color(layer):
    """レイヤー全体が 1 色で、透明なところがなければ "#rrggbb"。ちがえば None。"""
    w, h = layer.get_width(), layer.get_height()
    if w * h > MAX_READ:
        return None
    data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    first = data[:4]
    if len(first) < 4 or first[3] != 255 or data != first * (w * h):
        return None
    return "#" + first[:3].hex()


def to_box(image, layer, visible_only):
    _ok, x, y = layer.get_offsets()
    b = cssgen.Box(layer.get_name(), "image", x, y, layer.get_width(), layer.get_height(), opacity=layer.get_opacity())
    if isinstance(layer, Gimp.GroupLayer):
        b.kind = "group"
        b.children = [to_box(image, c, visible_only) for c in layer.get_children() if c.get_visible() or not visible_only]
    elif isinstance(layer, Gimp.TextLayer):
        size, unit = layer.get_font_size()
        _ok, _xres, yres = image.get_resolution()
        b.kind = "text"
        b.font = layer.get_font().get_name()
        b.size_px = textstyle.to_px(size, unit.get_factor(), yres)            # pt などは解像度で px に直す
        b.color = layerstyle.linear_to_hex(tuple(layer.get_color().get_rgba())[:3])   # get_rgba は直線の明るさ
        b.letter_spacing = layer.get_letter_spacing()
        b.justify = JUST.get(layer.get_justification())
    else:
        col = solid_color(layer)
        if col:
            b.kind, b.color = "fill", col
    return b


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤーから CSS を書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        preview = g("preview")
        out_dir = None if preview else export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        if g("scope") == "selected":
            if not drawables:
                raise ValueError("CSS にするレイヤーを選んでください")
            layers, visible_only = list(drawables), False
        else:
            layers, visible_only = [l for l in image.get_layers() if l.get_visible()], True
        f = image.get_file()
        src = Path(f.get_path()).name if f is not None and f.get_path() else image.get_name()
        boxes = [to_box(image, l, visible_only) for l in layers]
        css, names = cssgen.stylesheet(boxes, src)
        stem = Path(src).stem or "layers"
        if preview:
            lines = [f"CSS（{len(names)} 個のクラス。まだ書き出していません。「CSS を見るだけ」をオフにすると書き出します）"]
        else:
            out = export.reserve_output(out_dir, f"{stem}.css")
            try:
                out.write_text(css, encoding="utf-8")
            except Exception:
                export.release_output(out)
                raise
            lines = [f"CSS を書き出しました：{out.name}（{len(names)} 個のクラス）"]
        lines += css.rstrip("\n").split("\n")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:200]))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Css(Gimp.PlugIn):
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
        procedure.set_menu_label("レイヤーから CSS を書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")        # ファイルを書くツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("レイヤーの位置・大きさ・色・文字から CSS を作ります",
                                    "既定は見るだけ。書き出すときは、選んだフォルダに上書きせずに書きます。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        scope = Gimp.Choice.new()
        scope.add("visible", 0, "見えているレイヤー全部", "グループの中の見えているレイヤーも")
        scope.add("selected", 1, "選んだレイヤー", "グループを選ぶと、中のレイヤーも")
        procedure.add_choice_argument("scope", "CSS にするレイヤー", None, scope, "visible", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "書き出さずに、CSS を見るだけ", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出す先のフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    False, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Css.__gtype__, sys.argv)
