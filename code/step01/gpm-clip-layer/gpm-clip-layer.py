#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-20：クリッピングマスク（選んだレイヤーを、すぐ下のレイヤーの形の中だけに見せる）

すること
- 「クリップする」：選んだレイヤーと、すぐ下のレイヤーを、ふつうのグループに入れ、
  選んだレイヤーの合成を「背景に合わせて切り抜く」（CLIP_TO_BACKDROP）にする
  （グループに入れないと、下にあるすべてが「背景」になり、形で切り抜かれない。3.2.8 で確認）
- すぐ下が、このプラグインで作ったグループなら、その中のいちばん上に足す（何枚でも重ねられる）
- 「クリップを外す」：合成を「自動」に戻し、グループの外（すぐ上）に出す。
  下の形のレイヤーだけが残ったら、それも外に出してグループを消す

セキュリティと決まり
- 画素そのものは変えない（マスクも作らない）。下の形をあとで描き足しても、クリップがついてくる
- このプラグインが作ったグループには印（パラサイト gpm-clip-group）をつけ、名前では見分けない
- 位置の鍵がかかったレイヤーは動かさない
- 変更は、元に戻す（undo）の1回分にまとめる（画面で戻せるかは未検証）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない。ファイルを書かない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import adjust, gimp_io

PLUG_IN_PROC = "plug-in-gpm-clip-layer"
PLUG_IN_BINARY = "gpm-clip-layer"


def siblings(img, layer):
    parent = layer.get_parent()
    return parent, (parent.get_children() if parent else img.get_layers())


def is_clip_group(layer) -> bool:
    return layer is not None and layer.is_group() and adjust.CLIP_PARASITE in layer.get_parasite_list()


def check_movable(*layers):
    for layer in layers:
        if layer.get_lock_position():
            raise ValueError(f"位置の鍵がかかったレイヤーは動かせません：{layer.get_name()[:30]}")


def clip(img, layer):
    parent, items = siblings(img, layer)
    i = items.index(layer)
    if i + 1 >= len(items):
        raise ValueError("すぐ下にレイヤーがありません（同じ階層の中で、下にあるレイヤーにクリップします）")
    below = items[i + 1]
    if is_clip_group(below):
        check_movable(layer)
        img.reorder_item(layer, below, 0)
        layer.set_composite_mode(Gimp.LayerCompositeMode.CLIP_TO_BACKDROP)
        return below
    check_movable(layer, below)
    group = Gimp.GroupLayer.new(img, adjust.clip_group_name(below.get_name()))
    img.insert_layer(group, parent, i)
    group.attach_parasite(Gimp.Parasite.new(adjust.CLIP_PARASITE, Gimp.PARASITE_PERSISTENT, b"1"))
    img.reorder_item(below, group, 0)
    img.reorder_item(layer, group, 0)
    layer.set_composite_mode(Gimp.LayerCompositeMode.CLIP_TO_BACKDROP)
    return group


def release(img, layer):
    group = layer.get_parent()
    if not is_clip_group(group):
        raise ValueError("このレイヤーは、このプラグインで作ったクリップのグループの中にありません")
    parent, items = siblings(img, group)
    pos = items.index(group)
    kids = group.get_children()
    targets = kids[:-1] if layer == kids[-1] else [layer]   # 下の形を選んだら、全部外す
    will_empty = len(kids) - len(targets) == 1
    check_movable(*(kids if will_empty else targets))   # 動かすものを、先に全部確かめる
    for t in reversed(targets):
        t.set_composite_mode(Gimp.LayerCompositeMode.AUTO)
        img.reorder_item(t, parent, pos)
    rest = group.get_children()
    if len(rest) == 1:                                     # 形のレイヤーだけになったら、グループを消す
        _, items = siblings(img, group)
        img.reorder_item(rest[0], parent, items.index(group) + 1)
        img.remove_layer(group)
    return len(targets)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "クリッピングマスク", ["action"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer):
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error("レイヤーを1つだけ選んでください"))
    layer = drawables[0]
    action = config.get_property("action")
    image.undo_group_start()
    try:
        if action == "clip":
            group = clip(image, layer)
            msg = f"「{layer.get_name()[:30]}」を、「{group.get_name()[:40]}」の形の中だけに見せました"
        else:
            n = release(image, layer)
            msg = f"{n} 枚のクリップを外しました"
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    finally:
        image.undo_group_end()
    Gimp.displays_flush()
    Gimp.message(msg)
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class ClipLayer(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("クリッピングマスク...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("選んだレイヤーを、すぐ下のレイヤーの形の中だけに見せます",
                                    "ふつうのグループに入れて、合成を「背景に合わせて切り抜く」にします。画素は変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        action = Gimp.Choice.new()
        action.add("clip", 0, "クリップする", "")
        action.add("release", 1, "クリップを外す", "")
        procedure.add_choice_argument("action", "すること", None, action, "clip", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(ClipLayer.__gtype__, sys.argv)
