#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-54：アクリルキーホルダーの白版とカットラインを作る

すること
- 開いている画像の見えている状態（背景が透明な絵）から、新しい画像を作る
- 「白版」（不透明な所を少し内側に縮め、黒でぬったもの）、「絵」、「カットライン」の 3 つのレイヤーにする
- カットの形は、不透明な所を外へ広げ、くぼみの角を丸め、中の穴をふさぎ、金具の穴の出っぱりを足したもの
- うすい影・ぼかしがあれば、設定の画面と結果の文の最初に知らせる。最初は、カットの形に入れない
- 離れた絵があって、カットした形が 2 つ以上に分かれるときは断る
- 「作って書き出す」にすると、レイヤーつきの PSD と、確かめる用の PNG を、別の名前で書き出す（上書きしない）

セキュリティと決まり
- 開いている画像は変えない。保存先のフォルダの直下にだけ書く（T04・T05）
- できあがりの大きさは check_image_size に通す（T05）
- 絵の権利（キャラクター・ロゴ・写真）は確かめない。記事に書く（T16）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import acrylic as A, export, gimp_io, text
from gpm_core.safety import check_image_size, chosen_base

PROC = "plug-in-gpm-acrylic"
PLUG_IN_BINARY = "gpm-acrylic"
FIELDS = ["dpi", "offset-mm", "choke-mm", "soft-edges", "hole", "output-folder", "name", "mode"]
FMT = "R'G'B'A u8"
WHITE_RGB = (0, 0, 0)            # 白版は黒でぬる（印刷所の案内は K100%）
LINE_RGB = (255, 0, 0)           # カットラインの色（私が決めた色）
BACK = "#d9d9d9"                 # 確かめる用の PNG の地の色（透明なアクリルの見立て）


def read_visible(image):
    w, h = image.get_width(), image.get_height()
    check_image_size(w, h)
    tmp = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    try:
        layer = Gimp.Layer.new_from_visible(image, tmp, "見えている状態")
        tmp.insert_layer(layer, None, 0)
        if not layer.has_alpha():
            layer.add_alpha()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        tmp.delete()


def put_layer(img, name, w, h, data, x=0, y=0):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.set_offsets(x, y)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    layer.update(0, 0, w, h)
    return layer


def solid(rows, W, H, rgb):
    out = bytearray(W * H * 4)
    for i, c in enumerate(rgb):
        out[i::4] = bytes((c,)) * (W * H)
    out[3::4] = A.to_alpha(rows, W)
    return bytes(out)


def build(px, w, h, r):
    img = Gimp.Image.new(r.W, r.H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    img.set_resolution(r.dpi, r.dpi)
    put_layer(img, "白版", r.W, r.H, solid(r.white, r.W, r.H, WHITE_RGB))
    put_layer(img, "絵", w, h, px, r.ox, r.oy)
    put_layer(img, "カットライン", r.W, r.H, solid(r.line, r.W, r.H, LINE_RGB))
    img.undo_enable()
    return img


def preview(img):
    """白版を隠し、灰色の地に、絵とカットラインだけを重ねた写し。"""
    flat = img.duplicate()
    for layer in flat.get_layers():
        if layer.get_name() == "白版":
            layer.set_visible(False)
    gimp_io.flatten_onto(flat, BACK)
    return flat


def make(image, dpi, offset_mm, choke_mm, soft, hole, out_dir, name, mode):
    if mode not in A.MODES:
        raise A.AcrylicError("することの選び方がちがいます")
    name = text.check_user_text("保存する名前", name, 60)
    w, h = image.get_width(), image.get_height()
    px = read_visible(image)
    r = A.make(px, w, h, dpi, offset_mm, choke_mm, hole, soft)
    out = A.describe(r, hole)
    out.append("白版は黒、カットラインは赤（RGB）の画素で描きました。パスやスポットカラーを求める印刷所には、そのままでは出せません")
    if mode == "preview":
        return None, [], out
    if out_dir is None:
        raise A.AcrylicError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    img = build(px, w, h, r)
    targets = []
    try:
        targets.append(export.reserve_output(dst, f"{name}.psd"))
        gimp_io.export_image(img, targets[0], "psd")
        targets.append(export.reserve_output(dst, f"{targets[0].stem}_確認.png"))
        flat = preview(img)
        try:
            gimp_io.export_image(flat, targets[1], "png")
        finally:
            flat.delete()
    except Exception:
        for t in targets:
            export.release_output(t)
        img.delete()
        raise
    return img, targets, out + [f"→ {t.name}" for t in targets]


def run(procedure, run_mode, image, drawables, config, data):
    interactive = run_mode == Gimp.RunMode.INTERACTIVE
    if interactive:
        try:
            note = A.soft_note(A.soft_edges(read_visible(image), image.get_width(), image.get_height()))
        except Exception as e:
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
        if not gimp_io.show_dialog(procedure, config, "白版とカットライン", FIELDS, PLUG_IN_BINARY, note):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        img, targets, out = make(image, g("dpi"), g("offset-mm"), g("choke-mm"), g("soft-edges"), g("hole"),
                                 gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    if img is not None:
        if interactive:
            Gimp.Display.new(img)
        else:
            img.delete()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, targets[0].name if targets else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Acrylic(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("アクリルキーホルダーの白版とカットライン...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しい画像を作って書き出すので「ファイル」
        procedure.set_documentation("背景が透明な絵から、白版・絵・カットラインの 3 つのレイヤーの新しい画像を作ります",
                                    "開いている画像は変えません。最初は見るだけです。書き出すときは別の名前で保存します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("dpi", "解像度（dpi。印刷所の指定）", None, A.DPI[0], A.DPI[1], A.DPI[2], rw)
        procedure.add_double_argument("offset-mm", "絵からカットラインまで（mm）", None,
                                      A.OFFSET_MM[0], A.OFFSET_MM[1], A.OFFSET_MM[2], rw)
        procedure.add_double_argument("choke-mm", "白版を内側に縮める幅（mm）", None,
                                      A.CHOKE_MM[0], A.CHOKE_MM[1], A.CHOKE_MM[2], rw)
        soft = Gimp.Choice.new()
        for i, (k, label) in enumerate(A.SOFTS.items()):
            soft.add(k, i, label, "")
        procedure.add_choice_argument("soft-edges", "うすい影・ぼかし", None, soft, "exclude", rw)
        hole = Gimp.Choice.new()
        for i, (k, label) in enumerate(A.HOLES.items()):
            hole.add(k, i, label, "")
        procedure.add_choice_argument("hole", "金具の穴", None, hole, "top", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("name", "保存する名前（.psd がつく）", None, "キーホルダー", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(A.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出した PSD の名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Acrylic.__gtype__, sys.argv)
