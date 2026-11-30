#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-36：周波数分離レタッチ一式（Affinity Photo の「周波数分離」の代わり。手で直すための 2 つの層を作る）

すること
- 選んだレイヤーを「低い周波数（色とむら）」と「高い周波数（きめ）」の 2 つのレイヤーに分け、グループにまとめて上に足す
- 低い層はガウスぼかし。高い層は (元 − 低い層) / 2 + 128 を「リニアライト」で重ねる。2 つを重ねると元にもどる
- 足す前に、重ねた結果と元をくらべ、いちばん大きいちがいと、1 を超えてちがう画素の数を出す（目安）。1 を超えてちがえば足さない

決まり
- AI ではない。ネットにはつながない。外のライブラリは使わない（計算は core.freqsep）
- 元のレイヤーの画素は変えない。足すのはグループ 1 つ（中にレイヤー 2 つ）。既定は「見るだけ」（確かめる画面）
- 画像の精度のまま計算する。8 ビットの画像は 8 ビットで、16 ビット・32 ビットなどの画像は小数（float）で分け、同じ精度でくらべる
- 直すのは人。最後は 100% 表示で、目で確かめる
"""
import sys
from array import array

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import freqsep, gimp_io, safety

PROC = "plug-in-gpm-freqsep"
PLUG_IN_BINARY = "gpm-freqsep"
FIELDS = ["radius", "preview"]
FMT8 = "R'G'B'A u8"
FMTF = "R'G'B'A float"


def pick_layer(image, drawables):
    layers = [d for d in drawables if isinstance(d, Gimp.Layer)] or list(image.get_selected_layers())
    if len(layers) != 1:
        raise ValueError("分けるレイヤーを 1 つだけ選んでください")
    layer = layers[0]
    if layer.is_group() or layer.get_parent() is not None:
        raise ValueError("グループと、グループの中のレイヤーは使えません。グループの外に出してから使ってください")
    if layer.get_mode() != Gimp.LayerMode.NORMAL or layer.get_opacity() < 100.0:
        raise ValueError("モードが「標準」で、不透明度 100 のレイヤーだけ分けられます（重ねたときの見え方が変わるため）")
    return layer, list(image.get_layers()).index(layer)


class Work:
    """この画像の精度での読み書き（8 ビットなら bytes、それより細かければ小数の array）。"""

    def __init__(self, image):
        self.precision = image.get_precision()
        self.nick = self.precision.value_nick
        self.eight = freqsep.is_eight_bit(self.nick)
        self.fmt = FMT8 if self.eight else FMTF

    def read(self, drawable, w, h):
        raw = bytes(drawable.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, self.fmt, Gegl.AbyssPolicy.NONE))
        if self.eight:
            return raw
        out = array("f")
        out.frombytes(raw)
        return out

    def raw(self, px):
        return px if self.eight else px.tobytes()

    def high(self, orig, low):
        return freqsep.high_bytes(orig, low) if self.eight else freqsep.high_floats(orig, low)

    def compare(self, got, want):
        return freqsep.compare(got, want) if self.eight else freqsep.compare_floats(got, want)

    def new_image(self, w, h):
        return Gimp.Image.new_with_precision(w, h, Gimp.ImageBaseType.RGB, self.precision)


def put_layer(work, image, parent, name, w, h, px, mode, index=0):
    layer = Gimp.Layer.new(image, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, mode)
    image.insert_layer(layer, parent, index)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), work.fmt, work.raw(px))
    buf.flush()
    layer.update(0, 0, w, h)
    if mode == Gimp.LayerMode.LINEAR_LIGHT:              # 128 を「何も変えない」にするため、ガンマのままの値で重ねる
        layer.set_blend_space(Gimp.LayerColorSpace.RGB_PERCEPTUAL)
        layer.set_composite_space(Gimp.LayerColorSpace.RGB_PERCEPTUAL)
    return layer


def low_pass(work, layer, w, h, radius):
    """ガウスぼかしをかけた複製の画素（別の画像の中で。元の画像の選択範囲に左右されない。精度は元の画像と同じ）。"""
    tmp = work.new_image(w, h)
    try:
        copy = put_layer(work, tmp, None, "低い", w, h, work.read(layer, w, h), Gimp.LayerMode.NORMAL)
        f = Gimp.DrawableFilter.new(copy, "gegl:gaussian-blur", "低い周波数")
        cfg = f.get_config()
        cfg.set_property("std-dev-x", radius)
        cfg.set_property("std-dev-y", radius)
        cfg.set_property("abyss-policy", "clamp")         # ふちを透明と混ぜない
        copy.merge_filter(f)
        return work.read(copy, w, h)
    finally:
        tmp.delete()


def seen(work, w, h, parts):
    """レイヤー（画素・モード）を重ねて見える色（白の上で平らにする。精度は元の画像と同じ）。"""
    tmp = work.new_image(w, h)
    try:
        group = Gimp.GroupLayer.new(tmp, "確かめ")
        tmp.insert_layer(group, None, 0)
        for k, (px, mode) in enumerate(parts):
            put_layer(work, tmp, group, f"層{k}", w, h, px, mode, 0)
        gimp_io.flatten_onto(tmp, "#FFFFFF")
        return work.read(tmp.get_layers()[0], w, h)
    finally:
        tmp.delete()


def separate(work, layer, w, h, radius):
    orig = work.read(layer, w, h)
    low = low_pass(work, layer, w, h, radius)
    high = work.high(orig, low)
    want = seen(work, w, h, [(orig, Gimp.LayerMode.NORMAL)])
    got = seen(work, w, h, [(low, Gimp.LayerMode.NORMAL), (high, Gimp.LayerMode.LINEAR_LIGHT)])
    return low, high, work.compare(got, want)


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "周波数分離", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        layer, index = pick_layer(image, drawables)
        w, h = layer.get_width(), layer.get_height()
        work = Work(image)
        freqsep.check_size(w, h, work.eight)
        radius = freqsep.check_radius(g("radius"), w, h) if g("radius") > 0 else float(freqsep.suggest_radius(w, h))
        low, high, (worst, bad) = separate(work, layer, w, h, radius)
        name = safety.clean_text(layer.get_name())[:40]
        shown = f"{worst}" if work.eight else f"{worst:.3g}"
        lines = [f"「{name}」（{w}×{h}）を、ぼかしの大きさ {radius:g} で、低い周波数（色とむら）と高い周波数（きめ）に分ける",
                 f"2 つを重ねた結果と元のちがい：いちばん大きいところ {shown}/255、1 を超えてちがう画素 {bad} 個（目安。100% 表示で目でも確かめてください）"]
        if not work.eight:
            lines.insert(1, f"画像の精度 {freqsep.precision_label(work.nick)} のまま、小数で分けて、小数でくらべた（8 ビットにはしない）")
        if worst > 1:
            raise ValueError(f"重ねても元にもどりません（ちがい {shown}/255）。レイヤーは足していません")
        if g("preview"):
            lines.insert(0, "まだ足していません（「見るだけ」をオフにすると、グループを足します。元のレイヤーは変えません）")
        else:
            ok, ox, oy = layer.get_offsets()
            image.undo_group_start()
            try:
                group = Gimp.GroupLayer.new(image, f"周波数分離（{name}・{radius:g}）")
                image.insert_layer(group, None, index)
                group.set_offsets(ox, oy)
                for px, mode, title in ((low, Gimp.LayerMode.NORMAL, "低い周波数（色とむら）"),
                                        (high, Gimp.LayerMode.LINEAR_LIGHT, "高い周波数（きめ）")):
                    part = put_layer(work, image, group, title, w, h, px, mode, 0)
                    part.set_offsets(ox, oy)
            finally:
                image.undo_group_end()
            lines.insert(0, f"グループ「周波数分離（{name}・{radius:g}）」を足しました（中は「高い周波数（きめ）」と「低い周波数（色とむら）」。元の「{name}」は変えていません）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class FreqSep(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("RGB*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("周波数分離...")
        procedure.add_menu_path("<Image>/Layer/GPM")              # 新しいレイヤーを足すツールは「レイヤー」
        procedure.set_documentation("選んだレイヤーを、色とむら（低い周波数）と、きめ（高い周波数）の 2 つのレイヤーに分けます",
                                    "既定は見るだけ。オフにするとグループを足します。元のレイヤーは変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_double_argument("radius", "ぼかしの大きさ（0 なら短い辺の 1/150）", None, 0.0, freqsep.RADIUS[1], 0.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "足さずに、数だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FreqSep.__gtype__, sys.argv)
