#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-40：写真コラージュのテンプレート（Canva のフォトグリッド・フレームの代わり。枠に写真をはめるだけ）

すること
- 4 つのテンプレート（田の字・左に大きく・上に大きく・縦長 3 枚）から 1 つ選び、新しい画像に枠を作る
- 選んだフォルダの写真を、名前の順に枠へはめる。既定は「枠いっぱい（はみ出す分は真ん中で切る）」
- 写真は 1 枚ずつ別のレイヤー（「枠 1：名前」）。写真のない枠は灰色のレイヤーで残す

決まり
- AI ではない。ネットにつながない。元の写真は読むだけ。新しい画像は保存しない
- 写真は、リンクをたどらずに開いて終わりまで形を確かめ（3-37 と同じ）、GIMP が読んだ大きさが頭と同じかも確かめる
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject, Gio

from gpm_core import collage, export, gimp_io, safety, symbols
from gpm_core import text as ptext

PROC = "plug-in-gpm-collage"
PLUG_IN_BINARY = "gpm-collage"
FIELDS = ["input-folder", "template", "width", "height", "gap", "margin", "fit", "background"]
EMPTY = "#D9D9D9"
FIT_TEXT = {"cover": "枠いっぱい（はみ出す分は真ん中で切る）", "contain": "全部見せる（すき間は地の色）"}


def short(name):
    return safety.clean_text(name)[:60]


def pick(folder, n):
    """枠に入れる写真（パス, 幅, 高さ, EXIF の向き）と、飛ばした写真の理由。"""
    files, skipped = export.list_images(folder)
    good, why = [], [f"{short(a)}：{b}" for a, b in skipped]
    for p in files:
        if len(good) >= n:
            why.append(f"{short(p.name)}：枠が足りないので入れませんでした")
            continue
        try:
            data, kind, w, h = symbols.read_part(p)
            good.append((p, w, h, collage.jpeg_orientation(data) if kind == "JPEG" else 1))
        except symbols.SymbolError as e:
            why.append(f"{short(p.name)}：{e}")
    return good, why


def run(procedure, config, data):
    g = config.get_property
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "写真コラージュ", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img = None
    try:
        boxes = collage.cells(g("template"), g("width"), g("height"), g("gap"), g("margin"))
        how = g("fit")
        bg = ptext.check_color(g("background"))
        folder = gimp_io.gfile_to_path(g("input-folder"))
        if folder is None or not folder.is_dir():
            raise ValueError("写真のフォルダを選んでください")
        photos, why = pick(folder, len(boxes))
        if not photos:
            raise ValueError("はめられる写真がありません（" + ("。".join(why[:5]) if why else "フォルダの直下に、写真のファイルがありません") + "）")
        collage.check_total([(w, h) for _, w, h, _ in photos])     # 読みこむ前に、画素の合計を見る
        img = Gimp.Image.new(g("width"), g("height"), Gimp.ImageBaseType.RGB)
        gimp_io.add_rect_layer(img, None, "地", 0, 0, g("width"), g("height"), bg)
        lines = []
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
            k = 0
            for i, box in enumerate(boxes, 1):
                bx, by, bw, bh = box
                layer = None
                while layer is None and k < len(photos):
                    p, w0, h0, turn = photos[k]
                    k += 1
                    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(p)))
                    if l is None:
                        why.append(f"{short(p.name)}：GIMP で読めませんでした")
                    elif not collage.size_ok((l.get_width(), l.get_height()), (w0, h0), turn):
                        l.delete()
                        why.append(f"{short(p.name)}：GIMP が読んだ大きさが、ファイルの頭の {w0}×{h0} とちがいます（入れかえられたかもしれません）")
                    else:
                        layer = l
                if layer is None:
                    gimp_io.add_rect_layer(img, None, f"枠 {i}（写真なし）", bx, by, bw, bh, EMPTY)
                    lines.append(f"枠 {i}（{bw}×{bh}）：写真なし（灰色のまま）")
                    continue
                w0, h0 = layer.get_width(), layer.get_height()       # EXIF の向きで回したあとの大きさ
                img.insert_layer(layer, None, 0)
                layer.set_name(f"枠 {i}：{short(p.name)}")
                x, y, w, h = collage.place(w0, h0, box, how)
                layer.scale(w, h, False)
                layer.set_offsets(x, y)
                if how == "cover":                       # 枠の外にはみ出した分を切る（元の写真は変わらない）
                    layer.resize(bw, bh, x - bx, y - by)
                    layer.set_offsets(bx, by)
                _, ox, oy = layer.get_offsets()
                lines.append(f"枠 {i}（{bw}×{bh}）：{short(p.name)}（{w0}×{h0} → {w}×{h}、レイヤー {ox},{oy} {layer.get_width()}×{layer.get_height()}）")
        finally:
            Gimp.context_pop()
        head = [f"コラージュを作りました：{collage.TEMPLATE_TEXT[g('template')]}、{g('width')}×{g('height')}、"
                f"すき間 {g('gap')}・外の余白 {g('margin')}、{FIT_TEXT[how]}（新しい画像。保存はしていません）"]
        lines = head + lines + ([f"入れなかった写真：{t}" for t in why])
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
        Gimp.displays_flush()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, img))
    return rv


class Collage(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_menu_label("写真コラージュ（枠にはめる）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しい画像を開くツールは「ファイル」
        procedure.set_documentation("決まった枠のテンプレートに、フォルダの写真を名前の順にはめた、新しい画像を作ります",
                                    "元の写真は変えません。新しい画像は保存しません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "写真のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
        t = Gimp.Choice.new()
        for i, (k, label) in enumerate(collage.TEMPLATE_TEXT.items()):
            t.add(k, i, label, "")
        procedure.add_choice_argument("template", "テンプレート", None, t, "grid4", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("width", "幅", None, 64, 10000, 1080, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("height", "高さ", None, 64, 10000, 1080, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("gap", "枠と枠のすき間", None, 0, 400, 12, GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("margin", "外の余白", None, 0, 400, 24, GObject.ParamFlags.READWRITE)
        f = Gimp.Choice.new()
        for i, (k, label) in enumerate(FIT_TEXT.items()):
            f.add(k, i, label, "")
        procedure.add_choice_argument("fit", "はめかた", None, f, "cover", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "地の色（#RRGGBB）", None, "#FFFFFF", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "作った画像", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Collage.__gtype__, sys.argv)
