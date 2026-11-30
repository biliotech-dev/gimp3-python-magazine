#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-11：Camera Raw 風の補正（Camera Raw フィルターの代わり）

すること
- 色温度・露光量・白レベル・シャドウ・自然な彩度の 5 つを、1 つのダイアログで選ぶ
- GIMP 3.2 の GEGL のフィルターを、レイヤーに「あとから外せる形」で足す。元の画素は変えない
- もう一度かけると、前に足した自分のフィルターを外してから、新しい値で足し直す

決まり
- AI ではない。GIMP に入っているフィルターだけを使う。外部ライブラリ・ネット・外部コマンド・一時ファイルは使わない
- 「確定する」を選んだときだけ、最後に全部をまとめて画素に書きこむ（1 つずつ確定しない）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import camraw, gimp_io

PLUG_IN_PROC = "plug-in-gpm-camraw"
PLUG_IN_BINARY = "gpm-camraw"
FIELDS = list(camraw.NAMES) + ["merge"]


def is_plain(item):
    return isinstance(item, Gimp.Layer) and not item.is_group() and not isinstance(item, Gimp.TextLayer)


def remove_ours(layer):
    """前に足した、このツールのフィルターだけを外す。ほかのフィルターは残す。"""
    n = 0
    for f in list(layer.get_filters()):
        if camraw.is_ours(f.get_name()):
            f.delete()
            n += 1
    return n


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "Camera Raw 風の補正", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        if len(drawables) != 1 or not is_plain(drawables[0]):
            raise ValueError("補正したいふつうのレイヤーを 1 つだけ選んでください")
        layer = drawables[0]
        steps = camraw.plan({name: g(name) for name in camraw.NAMES})
        image.undo_group_start()
        try:
            removed = remove_ours(layer)                 # 重ねがけしない
            for op, name, props in steps:
                f = Gimp.DrawableFilter.new(layer, op, name)
                cfg = f.get_config()
                for key, value in props.items():
                    cfg.set_property(key, value)         # 足す前に設定する
                layer.append_filter(f)
            if g("merge") and steps:
                layer.merge_filters()                    # 最後にまとめて 1 回だけ確定
        finally:
            image.undo_group_end()
        lines = [f"「{layer.get_name()}」に、補正を {len(steps)} つ足しました" if steps else "補正の値がすべて 0 なので、何も足していません"]
        if removed:
            lines.append(f"前に足した補正 {removed} つは外して、新しい値に置きかえました" if steps else
                         f"前に足した補正 {removed} つを外しました")
        lines += [f"  {name.split('：', 1)[1]}：" + "・".join(f"{k} {v:g}" for k, v in props.items()) for _op, name, props in steps]
        lines.append("全部をまとめて、画素に確定しました" if g("merge") and steps else
                     "元の画素は変えていません（フィルターとして足しただけです）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class CamRaw(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("RGB*")
        procedure.set_menu_label("Camera Raw 風の補正...")
        procedure.add_menu_path("<Image>/Filters/GPM")
        procedure.set_documentation("色温度・露光量・白レベル・シャドウ・自然な彩度を、1 つのダイアログで補正します",
                                    "GIMP のフィルターを、あとから外せる形でレイヤーに足します。もう一度かけると、前の補正を置きかえます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        for key, label, lo, hi, default in camraw.SLIDERS:
            procedure.add_double_argument(key, label, None, lo, hi, default, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("merge", "画素に確定する", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(CamRaw.__gtype__, sys.argv)
