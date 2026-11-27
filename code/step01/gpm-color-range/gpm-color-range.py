#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-23：色域指定（明るさ・色合い・見本の色で、選択範囲を作る）

すること
- 選んだレイヤーの画素を調べ、プリセットに合う画素を選択範囲にする
  - 明るさ（ハイライト・中間調・シャドウ）：Y'（見た目の明るさ）で決める
  - 色合い（赤系・黄系・緑系・水色系・青系・赤紫系）：HSV の色相で決める。灰色は入れない
  - 見本の色に近い色：利用者が写真から選んだ色（スポイトで拾った描画色、または選択範囲の平均）の、
    色相・彩度・明度の前後の幅に入る画素。肌なども、決まった範囲ではなく、写真の中の色から選ぶ
- 選び方：新しく選ぶ／足す／引く／重なりだけ

セキュリティと決まり
- 画素は変えない。選択範囲だけを変える（作業用のチャンネルは、使い終わったら消す）
- 調べる画素は 1600 万まで（大きすぎる画像で止まらないように）
- プリセットは表にあるものだけ。受け取った文字を計算式や操作の名前にしない。幅は決まった範囲の数だけ
- 変更は、元に戻す（undo）の1回分にまとめる（画面で戻せるかは未検証）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
gi.require_version('Babl', '0.1')
from gi.repository import Gimp, GLib, GObject, Gegl, Babl

from gpm_core import colorrange, gimp_io

PLUG_IN_PROC = "plug-in-gpm-color-range"
PLUG_IN_BINARY = "gpm-color-range"
OPS = {"replace": Gimp.ChannelOps.REPLACE, "add": Gimp.ChannelOps.ADD,
       "subtract": Gimp.ChannelOps.SUBTRACT, "intersect": Gimp.ChannelOps.INTERSECT}
ROWS = 256                                    # 一度に読む行の数


def area(img, layer):
    """レイヤーのうち、画像の中にある四角（画像の座標）。"""
    _, ox, oy = layer.get_offsets()
    x0, y0 = max(0, ox), max(0, oy)
    x1 = min(img.get_width(), ox + layer.get_width())
    y1 = min(img.get_height(), oy + layer.get_height())
    if x1 <= x0 or y1 <= y0:
        raise ValueError("レイヤーが画像の外にあります")
    return ox, oy, x0, y0, x1 - x0, y1 - y0


def sample_from_selection(img, layer):
    """選択範囲の中の、レイヤーの画素の平均の色（R', G', B'）。"""
    ox, oy, x0, y0, w, h = area(img, layer)
    _, non_empty, sx1, sy1, sx2, sy2 = Gimp.Selection.bounds(img)
    if not non_empty:
        raise ValueError("見本にするところを、先に選択範囲で囲んでください")
    x1, y1 = max(x0, sx1), max(y0, sy1)
    x2, y2 = min(x0 + w, sx2), min(y0 + h, sy2)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("選択範囲が、このレイヤーと重なっていません")
    colorrange.check_pixels(x2 - x1, y2 - y1)
    rgba = bytes(layer.get_buffer().get(Gegl.Rectangle.new(x1 - ox, y1 - oy, x2 - x1, y2 - y1), 1.0,
                                        "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    weights = bytes(img.get_selection().get_buffer().get(Gegl.Rectangle.new(x1, y1, x2 - x1, y2 - y1), 1.0,
                                                         "Y u8", Gegl.AbyssPolicy.NONE))
    rgb = colorrange.mean_rgb(rgba, weights)
    if rgb is None:
        raise ValueError("選択範囲の中に、見本にできる画素がありません（透明なところだけです）")
    return rgb


def sample_from_foreground():
    data = Gimp.context_get_foreground().get_bytes(Babl.format("R'G'B'A u8")).get_data()
    return data[0], data[1], data[2]


def build_mask(img, layer, preset, sample=None, widths=None):
    ox, oy, x0, y0, w, h = area(img, layer)
    colorrange.check_pixels(w, h)
    luma = colorrange.kind(preset) == "luma"
    fmt = "Y'A u8" if luma else "HSVA float"
    src = layer.get_buffer()
    chan = Gimp.Channel.new(img, "gpm-色域指定（作業用）", img.get_width(), img.get_height(), 100,
                            Gegl.Color.new("black"))
    img.insert_channel(chan, None, 0)
    dst = chan.get_buffer()
    count = 0
    for top in range(0, h, ROWS):
        rows = min(ROWS, h - top)
        rect = Gegl.Rectangle.new(x0 - ox, y0 - oy + top, w, rows)      # レイヤーの座標
        raw = bytes(src.get(rect, 1.0, fmt, Gegl.AbyssPolicy.NONE))
        m = (colorrange.mask_from_luma_alpha(raw, preset) if luma
             else colorrange.mask_from_hsva(raw, preset, sample, widths))
        count += m.count(255)
        dst.set(Gegl.Rectangle.new(x0, y0 + top, w, rows), "Y u8", m)  # 画像の座標
    dst.flush()
    return chan, count, w * h


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "色域指定", ["preset", "operation", "hue-width", "sat-width", "val-width"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group():
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error("画素のあるレイヤーを1つだけ選んでください（グループは選べません）"))
    layer = drawables[0]
    chan = None
    image.undo_group_start()
    try:
        preset = colorrange.check_preset(config.get_property("preset"))
        op = OPS[config.get_property("operation")]
        sample = widths = rgb = None
        if colorrange.kind(preset) == "sample":
            widths = colorrange.check_widths(config.get_property("hue-width"), config.get_property("sat-width"),
                                             config.get_property("val-width"))
            rgb = sample_from_foreground() if preset == "sample-fg" else sample_from_selection(image, layer)
            sample = colorrange.sample_from_rgb(*rgb)
        chan, count, total = build_mask(image, layer, preset, sample, widths)
        image.select_item(op, chan)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    finally:
        if chan is not None:
            image.remove_channel(chan)
        image.undo_group_end()
    Gimp.displays_flush()
    label = colorrange.PRESETS[preset][0]
    if rgb is not None:
        label += f"・見本 {colorrange.hex_text(rgb)}"
    Gimp.message(f"「{label}」に合う画素は、調べた範囲の {colorrange.ratio_text(count, total)} でした。"
                 "選択範囲を目で確かめてください")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, count))
    return rv


class ColorRange(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("色域指定...")
        procedure.add_menu_path("<Image>/Select/GPM")
        procedure.set_documentation("明るさ・色合い・見本の色で、選択範囲を作ります",
                                    "選んだレイヤーの画素を調べます。画素は変えません。肌などは、写真の中の色をスポイトで拾うか、"
                                    "小さく囲んで見本にします。決まった肌の色の範囲は使いません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        preset = Gimp.Choice.new()
        for i, (pid, (label, _k, _r)) in enumerate(colorrange.PRESETS.items()):
            preset.add(pid, i, label, colorrange.HELP.get(pid, ""))
        procedure.add_choice_argument("preset", "選ぶもの", None, preset, "highlights", GObject.ParamFlags.READWRITE)
        op = Gimp.Choice.new()
        op.add("replace", 0, "新しく選ぶ", "")
        op.add("add", 1, "今の選択範囲に足す", "")
        op.add("subtract", 2, "今の選択範囲から引く", "")
        op.add("intersect", 3, "重なりだけ", "")
        procedure.add_choice_argument("operation", "選び方", None, op, "replace", GObject.ParamFlags.READWRITE)
        for prop, label, (lo, hi, default) in (("hue-width", "色相の幅（度・見本の前後）", colorrange.HUE_WIDTH),
                                               ("sat-width", "彩度の幅（見本の前後）", colorrange.SAT_WIDTH),
                                               ("val-width", "明度の幅（見本の前後）", colorrange.VAL_WIDTH)):
            procedure.add_double_argument(prop, label, "見本の色に近い色を選ぶときだけ使います", lo, hi, default,
                                          GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "選んだ画素の数", None, 0, GLib.MAXINT, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ColorRange.__gtype__, sys.argv)
