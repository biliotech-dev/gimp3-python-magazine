#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-63：印刷の細かい検査（小さい文字・細い線・黒の種類）

すること
- 見えている文字のレイヤーの大きさを、画像の解像度でポイント（pt）に直し、目安（既定 6pt）より小さいものを出す
- 見えている状態の画素から、目安（既定 0.3pt ≒ 0.1mm）より細い線を探す（薄く広がった線も、濃さを足して太さを出す）
- CMYK のプロファイルを選ぶと、黒っぽい文字の色を CMYK に直し、K だけの黒か、何色を重ねた黒かを出す
- 最初は「見るだけ」。「印をつけた画像を書き出す」にすると、見てほしい所を赤い枠で囲んだ PNG を書く（上書きしない）

セキュリティと決まり
- 開いている画像は変えない。コピーを作って読み、すぐ消す（T05）
- 結果は目安。「合格」とは言わない。印刷所のチェックと、自分の目での確かめを勧める（T17）
- プロファイルのファイルは 20MB まで、CMYK のものだけ使う。ファイルには何も書かない
- AI ではない。外のライブラリを入れない。ネットにつながない。外部コマンドを呼ばない
"""
import struct
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
gi.require_version('Babl', '0.1')
from gi.repository import Babl, Gegl, Gimp, GLib, GObject

from gpm_core import export, finecheck as F, gimp_io
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-finecheck"
PLUG_IN_BINARY = "gpm-finecheck"
FIELDS = ["min-pt", "line-pt", "cmyk-profile", "output-folder", "mode"]
FMT = "R'G'B'A u8"
RED, EDGE, PAD = "#E0201B", 3, 6


def cmyk_converter(profile):
    """sRGB の 3 バイト → C・M・Y・K（0〜1）。GEGL の色で、プロファイルの空間に直す（ステップ3-17 と同じ）。"""
    space = profile.get_space(Gimp.ColorRenderingIntent.RELATIVE_COLORIMETRIC)
    fmt_cmyk = Babl.format_with_space("CMYK float", space)
    fmt_rgb = Babl.format("R'G'B' u8")
    color = Gegl.Color.new("black")

    def to_cmyk(rgb):
        color.set_bytes(fmt_rgb, GLib.Bytes.new(bytes(rgb)))
        return struct.unpack("<4f", bytes(color.get_bytes(fmt_cmyk).get_data()))
    return to_cmyk


def pick_profile(gfile):
    path = gimp_io.gfile_to_path(gfile) if gfile is not None else None
    if path is None:
        return None
    data = F.read_profile_bytes(path)                              # リンクをたどらず、20MB まで（名前で開き直さない）
    try:
        prof = Gimp.ColorProfile.new_from_icc_profile(data)
    except Exception:
        prof = None
    if prof is None:
        raise F.FineError("ICC のプロファイルとして読めません。印刷所が配っている .icc・.icm を選んでください")
    if not prof.is_cmyk():
        raise F.FineError(f"CMYK のプロファイルではありません（{prof.get_label()[:40]}）。CMYK のものを選んでください")
    return prof


def text_infos(image, ppi):
    out = []
    fmt = Babl.format("R'G'B' u8")
    for _label, layer in gimp_io.walk_layers(image, unit="leaf"):
        if not isinstance(layer, Gimp.TextLayer):
            continue
        size, unit = layer.get_font_size()
        px = size if unit == Gimp.Unit.pixel() else size / unit.get_factor() * ppi
        rgb = tuple(bytes(layer.get_color().get_bytes(fmt).get_data())[:3])
        ok, x, y = layer.get_offsets()
        out.append(F.TextInfo(layer.get_name()[:40], px, rgb, (x, y, layer.get_width(), layer.get_height())))
    return out


def visible_rgba(image):
    dup = gimp_io.visible_copy(image, "png")
    try:
        layer = dup.get_layers()[0]
        w, h = layer.get_width(), layer.get_height()
        ok, ox, oy = layer.get_offsets()
        if (w, h, ox, oy) != (image.get_width(), image.get_height(), 0, 0):
            layer.resize(image.get_width(), image.get_height(), ox, oy)
            w, h = image.get_width(), image.get_height()
        return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        dup.delete()


def marked(image, boxes):
    """見えている状態のコピーに、赤い枠を描いて 1 枚にする。"""
    dup = gimp_io.visible_copy(image, "png")
    W, H = dup.get_width(), dup.get_height()
    for x, y, w, h in boxes:
        x0, y0 = max(0, x - PAD), max(0, y - PAD)
        x1, y1 = min(W, x + w + PAD), min(H, y + h + PAD)
        for rx, ry, rw, rh in ((x0, y0, x1 - x0, EDGE), (x0, y1 - EDGE, x1 - x0, EDGE),
                               (x0, y0, EDGE, y1 - y0), (x1 - EDGE, y0, EDGE, y1 - y0)):
            gimp_io.add_rect_layer(dup, None, "印", rx, ry, max(1, rw), max(1, rh), RED)
    dup.flatten()
    return dup


def make(image, min_pt, line_pt, prof_file, out_dir, mode):
    if mode not in F.MODES:
        raise F.FineError("することの選び方がちがいます")
    min_pt = F.check_range("文字の大きさの目安", min_pt, F.MIN_PT)
    line_pt = F.check_range("線の太さの目安", line_pt, F.LINE_PT)
    w, h = image.get_width(), image.get_height()
    F.check_pixels(w, h)
    ok, xres, yres = image.get_resolution()
    ppi = F.check_ppi(round(min(xres, yres), 3))
    if mode == "mark" and out_dir is None:
        raise F.FineError("保存先のフォルダを選んでください")
    prof = pick_profile(prof_file)                                  # 読む前に、全部を確かめる
    to_cmyk = cmyk_converter(prof) if prof else None
    texts = text_infos(image, ppi)
    tlines, tmarks = F.text_items(texts, ppi, min_pt, to_cmyk)
    ink = F.ink_bytes(visible_rgba(image))
    regions = F.thin_regions(ink, w, h, F.pt_to_px(line_pt, ppi))
    llines = F.line_items(regions, ppi, line_pt)
    out = [f"細かい検査（{w}×{h}・{ppi:g}ppi・{F.px_to_mm(w, ppi):.0f}×{F.px_to_mm(h, ppi):.0f}mm）",
           F.profile_line(prof.get_label() if prof else None)] + tlines + llines
    if not texts:
        out.append("－ 文字のレイヤーがありません（画素になった文字の大きさは測れません。細い線としては見ます）")
    out.append(F.NOTE)
    if mode == "preview":
        return [], out
    dst = chosen_base(out_dir)
    img = marked(image, [t.box for t in tmarks] + [r.box for r in regions])
    try:
        target = export.reserve_output(dst, F.REPORT)
        try:
            gimp_io.export_image(img, target, "png")
        except Exception:
            export.release_output(target)
            raise
    finally:
        img.delete()
    return [target], out + [f"→ {target.name}（赤い枠：{len(tmarks)} 個の文字・{len(regions)} か所の細い線）"]


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "印刷の細かい検査", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(image, g("min-pt"), g("line-pt"), g("cmyk-profile"),
                            gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class FineCheck(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("印刷の細かい検査（小さい文字・細い線・黒）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 入稿の前に使い、印の画像を書き出すので「ファイル」
        procedure.set_documentation("小さい文字・細い線・黒の種類を、印刷の目安で調べます",
                                    "画像は変えません。結果は目安です。最初は見るだけです。書き出すときは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_double_argument("min-pt", "文字の大きさの目安（pt）", None, F.MIN_PT[0], F.MIN_PT[1], F.MIN_PT[2], rw)
        procedure.add_double_argument("line-pt", "線の太さの目安（pt）", None, F.LINE_PT[0], F.LINE_PT[1], F.LINE_PT[2], rw)
        procedure.add_file_argument("cmyk-profile", "CMYK のプロファイル（印刷所の指定のもの）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(F.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出したファイルの数", None, 0, 1, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(FineCheck.__gtype__, sys.argv)
