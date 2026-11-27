#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-12：HDR に統合（露出合成）

すること
- 明るさを変えて撮った写真のレイヤーを 2〜5 枚選ぶと、白とびと黒つぶれの少ない 1 枚を、いちばん上に足す
- Mertens ほか 2007 の露出合成：くっきり・色の濃さ・ほどよい明るさで重みを決め、細かさの段ごとにまぜる
- 重ねる前に、写真のずれを 1 画素単位で確かめる（Ward 2003 の MTB とピラミッド）。ずれていれば断る。元のレイヤーは変えない

決まり
- AI ではない手元の計算。外部ライブラリ・ネット・外部コマンド・一時ファイルは使わない（DESIGN.md 7.1 の AI の決まりの外）
- 1 枚 100 万画素まで（T10）。本物の HDR（32 ビットの明るさ）は作らない。8 ビットの見た目の 1 枚を作る
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, hdrmerge

PLUG_IN_PROC = "plug-in-gpm-hdrmerge"
PLUG_IN_BINARY = "gpm-hdrmerge"
FIELDS = ["check-shift"]
FMT = "R'G'B'A u8"


def read(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def is_plain(item):
    return isinstance(item, Gimp.Layer) and not item.is_group() and not isinstance(item, Gimp.TextLayer)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "HDR に統合", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        layers = list(drawables)
        if not all(is_plain(d) for d in layers):
            raise ValueError("ふつうのレイヤーだけを選んでください（文字レイヤーとグループは使えません）")
        w, h = hdrmerge.check_layers([(l.get_width(), l.get_height()) for l in layers])   # 読む前に確かめる
        if len({tuple(l.get_offsets()[1:]) for l in layers}) != 1:
            raise ValueError("レイヤーの位置がそろっていません。同じ位置に重ねてから選んでください")
        n = w * h
        pxs = [read(l) for l in layers]
        ims = [hdrmerge.to_channels(p, n) for p in pxs]
        ref = hdrmerge.reference_index([sum(hdrmerge.gray(im)) / n for im in ims])
        if g("check-shift"):
            for k, l in enumerate(layers):
                if k == ref:
                    continue
                dx, dy, _e, _e0, edge = hdrmerge.find_shift(pxs[ref], pxs[k], w, h)
                if dx or dy:
                    # 探す範囲の端に当たったときは、向きも大きさも当てにならないので、範囲だけ書く
                    amount = (f" {hdrmerge.shift_floor(dx, dy)} 画素以上" if edge else
                              f"横に {-dx:+d}・縦に {-dy:+d} 画素")
                    raise ValueError(f"「{l.get_name()}」が、「{layers[ref].get_name()}」から"
                                     f"{amount}ずれています。先に位置を合わせてください")
        ws = [hdrmerge.weight(im, w, h) for im in ims]
        out = hdrmerge.to_bytes(hdrmerge.fuse(ims, w, h, weights=ws), n)
        top = min(layers, key=lambda l: image.get_item_position(l))
        image.undo_group_start()
        try:
            res = Gimp.Layer.new(image, "HDR に統合", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
            image.insert_layer(res, top.get_parent(), image.get_item_position(top))
            _ok, x, y = top.get_offsets()
            res.set_offsets(x, y)
            buf = res.get_buffer()
            buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, out)
            buf.flush()
            res.update(0, 0, w, h)
        finally:
            image.undo_group_end()
        sh = hdrmerge.shares(ws)
        lines = [f"「HDR に統合」を足しました（{len(layers)} 枚から）",
                 "ずれは確かめました（基準「" + layers[ref].get_name() + "」）" if g("check-shift") else "ずれは確かめていません",
                 "使われた割合：" + "・".join(f"{l.get_name()} {s * 100:.0f}%" for l, s in zip(layers, sh)),
                 "元のレイヤーは変えていません"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Layer, res))
    return rv


class HDRMerge(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES)
        procedure.set_image_types("RGB*")
        procedure.set_menu_label("HDR に統合...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("明るさを変えて撮った写真のレイヤーを、白とびと黒つぶれの少ない 1 枚にまとめます",
                                    "2〜5 枚のレイヤーを選んでください。ずれを確かめてから合成し、いちばん上に足します。元のレイヤーは変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_boolean_argument("check-shift", "ずれを確かめる", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足したレイヤー", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(HDRMerge.__gtype__, sys.argv)
