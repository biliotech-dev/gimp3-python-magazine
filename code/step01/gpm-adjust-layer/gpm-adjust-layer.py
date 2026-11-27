#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-19：調整レイヤー（下のレイヤーの見た目だけを変える、あとから直せる層）

すること
- 空のレイヤーグループを作り、合成を「パススルー」にして、非破壊フィルター（GEGL の操作）をつける
  （GIMP 3.2.8 で、パススルーのグループにつけたフィルターが、下のレイヤーの見え方を変えることを確認）
- 置く場所は、選んだレイヤーのすぐ上
- 範囲は「下のすべて」か「選んだレイヤーだけ」。選んだレイヤーだけのときは、
  ふつうのグループで、調整と選んだレイヤーを包む（グループの外には効かない）

セキュリティと決まり
- 画素そのものは変えない（元の画素が残ることをテストで確認）。XCF に保存すれば、あとから直せる
- 使う操作は、core.adjust の表にあるものだけ。文字で受け取った操作の名前を、そのまま GIMP に渡さない
- 強さは -100〜100 の整数だけ
- 変更は、元に戻す（undo）の1回分にまとめる（画面で戻せるかは未検証）
- 位置の鍵がかかったレイヤーは、包まない（動かさない）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import adjust, gimp_io

PLUG_IN_PROC = "plug-in-gpm-adjust-layer"
PLUG_IN_BINARY = "gpm-adjust-layer"


def siblings(img, layer):
    parent = layer.get_parent()
    return parent, (parent.get_children() if parent else img.get_layers())


def make_adjust_group(img, kind, strength, parent, position):
    """パススルーの空のグループに、フィルターを1つつけて、parent の position に入れる。"""
    op, params = adjust.preset_params(kind, strength)
    name = adjust.adjust_name(kind, strength)
    group = Gimp.GroupLayer.new(img, name)
    img.insert_layer(group, parent, position)
    group.set_mode(Gimp.LayerMode.PASS_THROUGH)       # ふつう（NORMAL）のままだと、下に効かない
    f = Gimp.DrawableFilter.new(group, op, name)
    cfg = f.get_config()
    for key, value in params:
        cfg.set_property(key, value)
    f.update()
    group.append_filter(f)
    return group


def add_adjustment(img, target, kind, strength, scope):
    adjust.preset_params(kind, strength)                # 先に確かめる（何も作らないうちに断る）
    if scope == "target" and target is None:
        raise ValueError("「選んだレイヤーだけ」にするときは、レイヤーを1つ選んでください")
    img.undo_group_start()
    try:
        if target is None:
            return make_adjust_group(img, kind, strength, None, 0)
        parent, items = siblings(img, target)
        pos = items.index(target) if target in items else 0
        if scope == "below":
            return make_adjust_group(img, kind, strength, parent, pos)
        if target.get_lock_position():
            raise ValueError("位置の鍵がかかったレイヤーは、グループで包めません")
        wrap = Gimp.GroupLayer.new(img, adjust.scope_group_name(target.get_name()))
        img.insert_layer(wrap, parent, pos)
        img.reorder_item(target, wrap, 0)
        return make_adjust_group(img, kind, strength, wrap, 0)
    finally:
        img.undo_group_end()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "調整レイヤー", ["kind", "strength", "scope"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    target = drawables[0] if len(drawables) == 1 and isinstance(drawables[0], Gimp.Layer) else None
    try:
        group = add_adjustment(image, target, config.get_property("kind"), config.get_property("strength"),
                               config.get_property("scope"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.displays_flush()
    Gimp.message(f"「{group.get_name()}」を足しました。画素そのものは変えていません")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Layer, group))
    return rv


class AdjustLayer(Gimp.PlugIn):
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
        procedure.set_menu_label("調整レイヤー...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("下のレイヤーの見え方だけを変える、あとから直せる調整を足します",
                                    "パススルーの空のグループに、非破壊フィルターをつけます。画素そのものは変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        kind = Gimp.Choice.new()
        for i, (key, (op, label, uses)) in enumerate(adjust.PRESETS.items()):
            kind.add(key, i, label, "")
        procedure.add_choice_argument("kind", "調整の種類", None, kind, "brightness", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("strength", "強さ（-100〜100）", None, adjust.MIN_STRENGTH, adjust.MAX_STRENGTH,
                                   20, GObject.ParamFlags.READWRITE)
        scope = Gimp.Choice.new()
        scope.add("below", 0, "下のすべて", "")
        scope.add("target", 1, "選んだレイヤーだけ", "")
        procedure.add_choice_argument("scope", "効く範囲", None, scope, "below", GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足した調整のグループ", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(AdjustLayer.__gtype__, sys.argv)
