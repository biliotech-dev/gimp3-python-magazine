#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-4：背景を消す（マスクつきの切り抜きレイヤーを足す）

すること
- 選んだレイヤーから「残すところ」のマスクを作り、レイヤーの複製にレイヤーマスクとしてつける
  （元のレイヤーは消さずに隠すだけ。マスクはあとから筆で直せる）
- マスクを作る相手は 2 つ
  - 単色の背景（AI なし）：白い紙の上の物撮りなど。手元の計算だけ。最初の値
  - rembg（自分のパソコンの AI）：GPM_AI_ALLOW_REAL_CALLS=1 のときだけ。要実機確認

セキュリティと決まり（DESIGN.md 7.1）
- 本物の AI は、はっきり許したときだけ。回数と時間に上限。1 回失敗したら止まる。ネットにつながない
- rembg のモデルは、決めた 2 つ（商用で使える表示のもの）だけ。手元にファイルがなければ動かさない
- 渡すのは一時フォルダの PNG だけ。返ってきたマスクは、大きさと形を確かめてから使う。一時フォルダは消す（T08）
- 元のレイヤーは変えない。作業中の選択範囲も元に戻す（T05）
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, Gio, GLib, GObject

from gpm_core import ai_guard, ai_runner, gimp_io
from gpm_core.layout import clip_box

PLUG_IN_PROC = "plug-in-gpm-cutout"
PLUG_IN_BINARY = "gpm-cutout"
FIELDS = ["provider", "threshold", "rembg-path", "model"]


def make_provider(config):
    g = config.get_property
    if g("provider") == "solid":
        return ai_runner.SolidBackground(g("threshold"))
    if not ai_guard.Budget.from_env(os.environ).real_allowed:
        raise ai_guard.RealCallsNotAllowed(f"rembg（AI）は呼びません。呼ぶときは {ai_guard.ENV_ALLOW}=1 を"
                                           "はっきり設定して GIMP を起動してください")
    return ai_runner.RembgCommand(g("rembg-path"), g("model"))


def send_layer(image, layer, folder):
    """レイヤー（画像の中に見える部分）を PNG にする。（位置と大きさ, 渡した大きさ）を返す。"""
    _ok, x, y = layer.get_offsets()
    box = clip_box(x, y, layer.get_width(), layer.get_height(), image.get_width(), image.get_height())
    if box is None:
        raise ValueError("レイヤーが画像の外にあります")
    one = gimp_io.layer_to_image(image, layer, fit="layer")
    try:
        size = ai_runner.inference_size(box[2], box[3])
        gimp_io.scale_to(one, *size)
        gimp_io.export_image(one, folder / "in.png", "png")
    finally:
        one.delete()
    return box, size


def mask_layer(image, box, size, mask_png):
    """マスクを確かめ、α に入れた PNG にして読みこみ、レイヤーの位置に合わせる。"""
    mask = ai_runner.read_mask(mask_png.read_bytes(), *size)
    alpha = mask_png.with_name("mask-alpha.png")
    alpha.write_bytes(ai_runner.alpha_png(mask))
    pic = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, image, Gio.File.new_for_path(str(alpha)))
    image.insert_layer(pic, None, 0)
    if (pic.get_width(), pic.get_height()) != (box[2], box[3]):
        pic.scale(box[2], box[3], False)
    pic.set_offsets(box[0], box[1])
    return pic


def cut_out(image, layer, provider):
    folder = Path(tempfile.mkdtemp(prefix="gpm-cutout-"))
    saved = None
    image.undo_group_start()
    try:
        box, size = send_layer(image, layer, folder)
        runner = ai_runner.Runner(provider, ai_guard.Budget.from_env(os.environ))
        runner.segment(folder / "in.png", folder / "mask.png")
        pic = mask_layer(image, box, size, folder / "mask.png")
        if not Gimp.Selection.is_empty(image):
            saved = Gimp.Selection.save(image)
        image.select_item(Gimp.ChannelOps.REPLACE, pic)
        image.remove_layer(pic)
        cut = layer.copy()
        image.insert_layer(cut, layer.get_parent(), image.get_item_position(layer))
        cut.set_name(f"{layer.get_name()}（切り抜き）")
        if cut.get_mask() is not None:
            cut.remove_mask(Gimp.MaskApplyMode.APPLY)
        cut.add_mask(cut.create_mask(Gimp.AddMaskType.SELECTION))
        layer.set_visible(False)
        return cut
    finally:
        if saved is not None:
            image.select_item(Gimp.ChannelOps.REPLACE, saved)
            image.remove_channel(saved)
        else:
            Gimp.Selection.none(image)
        image.undo_group_end()
        shutil.rmtree(folder, ignore_errors=True)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "背景を消す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group() \
                or isinstance(drawables[0], Gimp.TextLayer):
            raise ValueError("ふつうのレイヤーを 1 つだけ選んでください")
        layer = drawables[0]
        provider = make_provider(config)
        cut = cut_out(image, layer, provider)
        lines = [f"「{cut.get_name()}」を足しました（{provider.name}）",
                 f"元のレイヤー「{layer.get_name()}」は隠しただけです。マスクは筆で直せます"]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Layer, cut))
    return rv


class Cutout(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_image_types("RGB*, GRAY*")
        procedure.set_menu_label("背景を消す...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("選んだレイヤーの背景を消した複製を、レイヤーマスクつきで足します",
                                    "元のレイヤーは隠すだけです。AI（rembg）は、はっきり許したときだけ使います。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        prov = Gimp.Choice.new()
        prov.add("solid", 0, "単色の背景（AI なし）", "")
        prov.add("rembg", 1, "rembg（自分のパソコンの AI。要準備）", "")
        procedure.add_choice_argument("provider", "マスクを作る相手", None, prov, "solid", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("threshold", "背景との色の差（単色の背景）", None, 5, 100, 40,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("rembg-path", "rembg の実行ファイル（絶対パス）", None, "",
                                      GObject.ParamFlags.READWRITE)
        model = Gimp.Choice.new()
        for i, (k, v) in enumerate(ai_runner.ALLOWED_MODELS.items()):
            model.add(k, i, f"{k}（{v}）", "")
        procedure.add_choice_argument("model", "rembg のモデル", None, model, "u2net", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_layer_return_value("layer", "足したレイヤー", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Cutout.__gtype__, sys.argv)
