#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-25：画像アセットを書き出す（Photoshop の「画像アセット」（ジェネレーター）の代わり）

すること
- レイヤーとグループの名前に書いた指示（「logo.png, 200% logo@2x.png」「100x? thumbs/photo.jpg80%」など）を読んで、
  そのレイヤーだけを、決まった形式・大きさのファイルに書き出す
- 書き出す先は、保存した画像（XCF）の横の「名前-assets」フォルダ（Photoshop と同じ置き場所）
- 既定は「書き出さずに、一覧だけ見る」。一覧を確かめてから、オフにして書き出す

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 開いている画像は変えない（複製から書き出す）。メタデータは書き出さない
- レイヤーの名前は信用しない。フォルダの外に出る名前・使えない文字・同じ名前は、書き出さずに理由を出す。上書きはしない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import assetname, export, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-assets"
PLUG_IN_BINARY = "gpm-assets"
FIELDS = ["preview"]


def all_layers(image):
    """上から順に、グループの中も含めて (表示名, レイヤー) を返す。表示名は重ならないようにする。"""
    out, used = [], set()

    def visit(layers):
        for layer in layers:
            label, n = safety.clean_text(layer.get_name(), "?")[:60], 2
            while label in used:
                label = f"{safety.clean_text(layer.get_name(), '?')[:60]}（{n}）"
                n += 1
            used.add(label)
            out.append((label, layer))
            if layer.is_group():
                visit(layer.get_children())

    visit(image.get_layers())
    return out


def make_one(work, layer, a, dpi):
    """1 つのアセットの画像を作る。(画像, 幅, 高さ, 知らせる文)。キャンバスの外なら (None, ...)。"""
    one = gimp_io.layer_to_image(work, layer, "layer")
    if one is None:
        return None, 0, 0, None
    try:
        tw, th, note = assetname.target_size(a, one.get_width(), one.get_height(), dpi)
        gimp_io.scale_to(one, tw, th)
        if a.fmt == "jpeg" or a.bits == 24:
            gimp_io.flatten_onto(one, "#FFFFFF")                   # 透明なところは白（JPEG と PNG 24 ビット）
        elif a.bits == 8:
            one.convert_indexed(Gimp.ConvertDitherType.NONE, Gimp.ConvertPaletteType.GENERATE, 256, False, True, "")
    except Exception:
        one.delete()
        raise
    return one, tw, th, note


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "画像アセットを書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    preview = config.get_property("preview")
    try:
        f = image.get_file()
        existed = assetname.assets_folder_path(f.get_path() if f is not None else None).exists() if not preview else True
        base = assetname.assets_folder(f.get_path() if f is not None else None) if not preview else None
        if preview and f is None:
            raise ValueError("まだ保存していない画像です。先に XCF で保存してください（書き出すフォルダは、その横に作ります）")
        gimp_io.check_image_size(image.get_width(), image.get_height())
        dpi = image.get_resolution()[1]
        work = image.duplicate()                                     # 開いている画像には触れない
        lines, problems, done = [], [], 0
        try:
            gimp_io.to_rgb(work)
            layers = all_layers(work)
            plan, problems = assetname.plan([(label, layer.get_name()) for label, layer in layers])
            if not plan and not problems:
                raise ValueError("書き出しの指示（「logo.png」のような名前）のあるレイヤーがありません")
            by_label = dict(layers)
            for label, a in plan:
                layer = by_label[label]
                try:
                    one, tw, th, note = make_one(work, layer, a, dpi)
                    if one is None:
                        where = "" if a.source == label else f"の「{a.relpath}」"
                        problems.append(f"レイヤー「{label}」{where}：キャンバスの外にあるので、書き出しません")
                        continue
                    try:
                        if not preview:
                            folder = assetname.subfolder(base, a.folder)
                            out = export.reserve_output(folder, f"{a.stem}.{a.ext}")
                            try:
                                gimp_io.export_image(one, out, a.fmt, a.quality or 90)
                            except Exception:
                                export.release_output(out)
                                raise
                            if out.name != f"{a.stem}.{a.ext}":
                                note = (note + "。" if note else "") + f"同じ名前があったので「{out.name}」にしました（上書きしません）"
                    finally:
                        one.delete()
                    done += 1
                    lines.append(f"  {assetname.describe(a, tw, th)} ← レイヤー「{label}」" + (f"（{note}）" if note else ""))
                except Exception as e:                               # 1 つの失敗で全体を止めない
                    problems.append(f"レイヤー「{label}」の「{a.relpath}」：{gimp_io.short_error(e)}")
        finally:
            work.delete()
        if preview:
            head = f"書き出す予定の画像アセット：{done} 個（まだ書き出していません。「一覧だけ見る」をオフにすると書き出します）"
        elif done == 0 and not existed and assetname.remove_empty_tree(base):      # この回で作った空のフォルダは残さない
            head = f"画像アセットは 1 個も書き出していません（この回で作った空のフォルダ「{base.name}」は消しました）"
        else:
            head = f"画像アセットを {done} 個書き出しました（フォルダ：{base.name}）"
        lines = [head] + lines
        if problems:
            lines.append(f"書き出さなかったもの：{len(problems)} 個")
            lines += ["  " + p for p in problems]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Assets(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("画像アセットを書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")        # ファイルを書くツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("レイヤーの名前に書いた指示どおりに、レイヤーを画像ファイルに書き出します",
                                    "保存した画像の横の「名前-assets」フォルダに書きます。開いている画像は変えません。上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_boolean_argument("preview", "書き出さずに、一覧だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Assets.__gtype__, sys.argv)
