#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-7：拡大（生成アップスケール）

すること
- 見えている状態のコピーを 2・3・4 倍にした、新しい画像を作る。元の画像は変えない
- 最初の値は AI なし：GIMP の拡大（LoHalo）＋控えめなシャープ（0〜1.0）
- 「ドット絵」：1 画素をそのまま広げる（手元の計算。AI と同じ受け渡しの道を通る）
- 「Real-ESRGAN」：自分のパソコンに入れた realesrgan-ncnn-vulkan を呼ぶ（要実機確認）

決まり（DESIGN.md 7.1 の AI の決まり）
- Real-ESRGAN は GPM_AI_ALLOW_REAL_CALLS=1 のときだけ。呼ぶ回数・時間に上限、1 回失敗したら止まる
- 実行ファイルとモデルのフォルダは絶対パス。モデルは決めた 2 つだけ。.bin の SHA256 が合うときだけ
- その場でダウンロードしない。ネットにつながない。キーは読まない（子のプロセスに渡す環境変数からも消す）
- 受け渡しは PNG（JPEG は透明を持てない）。返ってきた画像は大きさを確かめてから使う。透明は元から戻す
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, Gio, GLib, GObject

from gpm_core import ai_guard, ai_runner, gimp_io, upscale

PLUG_IN_PROC = "plug-in-gpm-upscale"
PLUG_IN_BINARY = "gpm-upscale"
FIELDS = ["scale", "sharpen", "provider", "realesrgan-path", "model", "model-dir", "model-sha256"]
PROVIDERS = {"gimp": "GIMP の拡大（AI なし）", "pixel": "ドット絵のまま", "realesrgan": "Real-ESRGAN（AI・要設定）"}


def sharpen(layer, amount):
    """控えめなシャープ（GEGL の unsharp-mask）。0 なら何もしない。"""
    if amount <= 0:
        return
    gimp_io.apply_filter_steps(layer, [{"op": "gegl:unsharp-mask", "title": "シャープ", "opacity": 1.0,
                                        "values": [("std-dev", "double", 1.0), ("scale", "double", amount),
                                                   ("threshold", "double", 0.0)]}])


def make_provider(config, scale):
    g = config.get_property
    kind = g("provider")
    if kind == "pixel":
        return upscale.PixelCopy(scale)
    if kind != "realesrgan":
        raise ValueError(f"拡大のしかた「{str(kind)[:20]}」は知りません（gimp・pixel・realesrgan）")
    if not ai_guard.Budget.from_env(os.environ).real_allowed:
        raise ai_guard.RealCallsNotAllowed(f"Real-ESRGAN（AI）は呼びません。呼ぶときは {ai_guard.ENV_ALLOW}=1 を"
                                           "はっきり設定して GIMP を起動してください")
    return upscale.RealEsrganCommand(g("realesrgan-path"), g("model"), scale, g("model-dir"), g("model-sha256"))


def with_gimp(dup, nw, nh, amount):
    gimp_io.scale_to(dup, nw, nh)
    sharpen(dup.get_layers()[0], amount)
    return dup


def with_provider(dup, nw, nh, provider):
    """PNG で渡し、PNG で受け取る。大きさを確かめ、透明は元を GIMP で広げて戻す。"""
    src = dup.get_layers()[0]
    upscale.check_ai_input(dup.get_width(), dup.get_height())
    folder = Path(tempfile.mkdtemp(prefix="gpm-upscale-"))
    try:
        gimp_io.export_image(dup, folder / "in.png", "png")
        runner = ai_runner.Runner(provider, ai_guard.Budget.from_env(os.environ))
        runner.segment(folder / "in.png", folder / "out.png")
        with open(folder / "out.png", "rb") as f:
            upscale.check_result(f.read(64), nw, nh)
        out = Gimp.Image.new(nw, nh, Gimp.ImageBaseType.RGB)
        pic = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, out, Gio.File.new_for_path(str(folder / "out.png")))
        out.insert_layer(pic, None, 0)
        if src.has_alpha():
            shape = Gimp.Layer.new_from_drawable(src, out)
            out.insert_layer(shape, None, 0)
            Gimp.context_push()
            try:
                Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
                shape.scale(nw, nh, False)
            finally:
                Gimp.context_pop()
            shape.set_offsets(0, 0)
            out.select_item(Gimp.ChannelOps.REPLACE, shape)
            out.remove_layer(shape)
            if not pic.has_alpha():
                pic.add_alpha()
            pic.add_mask(pic.create_mask(Gimp.AddMaskType.SELECTION))
            pic.remove_mask(Gimp.MaskApplyMode.APPLY)
            Gimp.Selection.none(out)
        dup.delete()
        return out
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "拡大", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    dup = None
    try:
        scale, kind = g("scale"), g("provider")
        amount = upscale.check_sharp(g("sharpen"))
        w, h = image.get_width(), image.get_height()
        nw, nh = upscale.plan(w, h, scale)                      # 作る前に、拡大したあとの大きさを確かめる
        provider = None if kind == "gimp" else make_provider(config, scale)
        dup = gimp_io.visible_copy(image, "png")
        dup.get_layers()[0].resize_to_image_size()
        if provider is None:
            result = with_gimp(dup, nw, nh, amount)
            how = f"{PROVIDERS['gimp']}、シャープ {amount:g}"
        else:
            result = with_provider(dup, nw, nh, provider)
            how = provider.name
        dup = None
        result.get_layers()[0].set_name(f"{scale} 倍")
        if run_mode == Gimp.RunMode.INTERACTIVE:
            Gimp.Display.new(result)
        lines = [f"{w}×{h} を {scale} 倍（{nw}×{nh}）にした新しい画像を作りました（{how}）",
                 "元の画像は変えていません"]
    except Exception as e:
        if dup is not None:
            dup.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, result))
    return rv


class Upscale(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE
                                       | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("RGB*, GRAY*")
        procedure.set_menu_label("拡大（2・3・4 倍）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("見えている状態を 2・3・4 倍にした、新しい画像を作ります",
                                    "最初の値は AI なしの拡大です。Real-ESRGAN は設定したときだけ使います。"
                                    "元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("scale", "倍率", None, 2, 4, 2, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("sharpen", "シャープ（0〜1.0）", None, 0.0, upscale.SHARP_MAX, 0.5,
                                      GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        for i, (k, label) in enumerate(PROVIDERS.items()):
            choice.add(k, i, label, "")
        procedure.add_choice_argument("provider", "拡大のしかた", None, choice, "gimp", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("realesrgan-path", "realesrgan-ncnn-vulkan の場所（絶対パス）", None, "",
                                      GObject.ParamFlags.READWRITE)
        model = Gimp.Choice.new()
        for i, k in enumerate(upscale.MODELS):
            model.add(k, i, k, "")
        procedure.add_choice_argument("model", "モデル", None, model, "realesrgan-x4plus", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("model-dir", "モデルのフォルダ（絶対パス）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("model-sha256", "モデル（.bin）の SHA256", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "拡大した画像", None, True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Upscale.__gtype__, sys.argv)
