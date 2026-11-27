#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-9：SNS のセーフエリア（文字や顔が、隠れる場所に入っていないかを見る）

すること
- 「ガイドを重ねる」：開いている画像のいちばん上に、隠れる範囲を赤く塗ったグループを足す
- 「確かめる」：文字のレイヤーと、名前が [守る] で始まるレイヤーが、安全な範囲に収まっているかを
  調べて、一覧（CSV）と確認用の画像（PNG）を保存する

セキュリティの方針
- 最初から入っている数字は、公式の説明にあるものだけ。ほかは JSON のレシピで書く（T07）
- レシピの中の URL は記録するだけで、開かない（ネットにつながない）
- 確認用の画像は、保存先の直下にだけ書き、上書きしない（T04・T05）。メタデータは入れない（T09）
- 開いている画像は、「ガイドを重ねる」で足すグループと、向きを直すとき以外は変えない
- eval・pickle・外部コマンドは使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, sns
from gpm_core.report import write_report
from gpm_core.safety import check_image_size

PLUG_IN_PROC = "plug-in-gpm-safe-area"
PLUG_IN_BINARY = "gpm-safe-area"
REPORT_NAME = "gpm-safe-area-report.csv"
GUIDE_PREFIX = "GPM セーフエリア"
KEEP_PREFIXES = ("[守る]", "[keep]")
MAX_TARGETS = 200
BAND_COLOR, BAND_OPACITY = "#E53935", 40.0
NG_COLOR = "#FFD600"


def choose_preset(config_preset, recipe_path, preset_id):
    if config_preset != "recipe":
        return sns.BUILTIN_PRESETS[config_preset]
    if recipe_path is None:
        raise ValueError("「レシピで決める」のときは、レシピのファイルを選んでください")
    return sns.pick_preset(sns.load_safe_recipe_file(recipe_path), (preset_id or "").strip())


def is_guide(layer):
    return layer.get_name().startswith(GUIDE_PREFIX)


def find_targets(img):
    """調べる対象：見えている文字のレイヤーと、名前が [守る] で始まるレイヤー。"""
    out = []
    skip_ids = set()
    for layer, shown in gimp_io.walk_all_layers(img):
        if is_guide(layer):
            skip_ids.update(c.get_id() for c, _ in _descendants(layer))
            continue
        if layer.get_id() in skip_ids or not shown:
            continue
        name = layer.get_name()
        if layer.is_text_layer():
            out.append((layer, "文字"))
        elif name.lower().startswith(KEEP_PREFIXES):
            out.append((layer, "守る"))
    if len(out) > MAX_TARGETS:
        raise ValueError(f"調べる対象は {MAX_TARGETS} 個までです（{len(out)} 個あります）")
    return out


def _descendants(group):
    res = []
    if group.is_group():
        for c in group.get_children():
            res.append((c, True))
            res.extend(_descendants(c))
    return res


def add_guide(img, preset):
    """開いている画像に、隠れる範囲のグループを足す（元に戻すの1回分）。"""
    w, h = img.get_width(), img.get_height()
    rect = sns.safe_rect(w, h, preset)
    img.undo_group_start()
    try:
        group = Gimp.GroupLayer.new(img, f"{GUIDE_PREFIX}：{preset.label}")
        img.insert_layer(group, None, 0)
        for name, x, y, bw, bh in sns.bands(w, h, rect):
            gimp_io.add_rect_layer(img, group, f"隠れる範囲（{name}）", x, y, bw, bh,
                                   BAND_COLOR, BAND_OPACITY)
    finally:
        img.undo_group_end()
    return rect


def check(img, preset, out_dir):
    out_dir = export.check_out_dir(out_dir)
    w, h = img.get_width(), img.get_height()
    check_image_size(w, h)
    rect = sns.safe_rect(w, h, preset)
    rows = []
    if sns.ratio_differs(w, h, preset):
        cw, ch = preset.canvas
        rows.append(["（画像全体）", "比率", "注意",
                     f"比率が基準（{cw}x{ch}）と違います。表示のされ方が変わることがあります", f"{w}x{h}"])
    work = img.duplicate()            # 選択範囲を使うので、複製で調べる
    ng_boxes = []
    try:
        targets = find_targets(work)
        for layer, kind in targets:
            name = layer.get_name()
            ok, lx, ly = layer.get_offsets()
            over_canvas = lx < 0 or ly < 0 or lx + layer.get_width() > w or ly + layer.get_height() > h
            box = gimp_io.content_bounds(work, layer)
            if box is None:
                rows.append([name, kind, "飛ばした", "キャンバスの中に、色のついた部分がありません", ""])
                continue
            sides = sns.outside_sides(box, rect)
            area = f"{box[0]},{box[1]},{box[2]}x{box[3]}"
            if sides:
                rows.append([name, kind, "はみ出し", "・".join(sides), area])
                ng_boxes.append(box)
            elif over_canvas:
                rows.append([name, kind, "注意", "レイヤーがキャンバスの外まで広がっています", area])
            else:
                rows.append([name, kind, "OK", "", area])
        # 確認用の画像：見えている状態＋隠れる範囲＋はみ出した対象の枠
        for layer, _ in gimp_io.walk_all_layers(work):
            if is_guide(layer):
                layer.set_visible(False)
        gimp_io.to_rgb(work)
        if not any(l.get_visible() for l in work.get_layers()):
            raise ValueError("見えているレイヤーがありません")
        work.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        for name, x, y, bw, bh in sns.bands(w, h, rect):
            gimp_io.add_rect_layer(work, None, name, x, y, bw, bh, BAND_COLOR, BAND_OPACITY)
        t = max(2, round(min(w, h) / 300))   # 枠の太さ
        for bx, by, bw, bh in ng_boxes:
            for x, y, ww, hh in ((bx, by, bw, t), (bx, by + bh - t, bw, t),
                                 (bx, by, t, bh), (bx + bw - t, by, t, bh)):
                gimp_io.add_rect_layer(work, None, "はみ出し", x, y, max(1, ww), max(1, hh), NG_COLOR)
        work.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        gimp_io.strip_metadata(work)
        src = gimp_io.source_path(img) or Path("untitled")
        preview = export.reserve_output(out_dir, export.output_name(src, "png", "_safe-area"))
        try:
            gimp_io.export_image(work, preview, "png")
        except Exception:
            export.release_output(preview)
            raise
    finally:
        work.delete()
    report = export.reserve_output(out_dir, REPORT_NAME)
    write_report(report, ["対象", "種類", "結果", "はみ出した辺／理由", "範囲(x,y,幅x高さ)"], rows)
    ng = sum(1 for r in rows if r[2] == "はみ出し")
    return ng, len(targets), preview, report, rect


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "SNS のセーフエリア",
                                   ["mode", "preset", "recipe-file", "preset-id",
                                    "output-folder", "fix-orientation"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        preset = choose_preset(config.get_property("preset"),
                               gimp_io.gfile_to_path(config.get_property("recipe-file")),
                               config.get_property("preset-id"))
        if gimp_io.orientation_tag(image) not in (0, 1):
            if not config.get_property("fix-orientation"):
                raise ValueError("向きの情報がついたままです。先に向きを直してください")
            gimp_io.fix_orientation_in_place(image)
        if config.get_property("mode") == "overlay":
            x, y, w, h = add_guide(image, preset)
            msg = f"セーフエリア：ガイドを重ねました（安全な範囲 {w}x{h}、左上 {x},{y}）"
        else:
            ng, n, preview, report, _ = check(
                image, preset, gimp_io.gfile_to_path(config.get_property("output-folder")))
            msg = f"セーフエリア：{n} 個中、はみ出し {ng} 個。確認用の画像：{preview.name}／一覧：{report.name}"
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    Gimp.message(msg)
    return procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)


class SafeArea(Gimp.PlugIn):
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
        procedure.set_menu_label("SNS のセーフエリア...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("文字や顔が、SNS の画面で隠れる場所に入っていないかを見ます",
                                    "最初から入っている数字は、公式の説明にあるものだけです。"
                                    "ほかは JSON のレシピで書きます。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        mode = Gimp.Choice.new()
        mode.add("overlay", 0, "ガイドを重ねる（開いている画像にグループを足す）", "")
        mode.add("check", 1, "確かめる（一覧と確認用の画像を保存）", "")
        procedure.add_choice_argument("mode", "すること", None, mode, "overlay",
                                      GObject.ParamFlags.READWRITE)
        preset = Gimp.Choice.new()
        for i, p in enumerate(sns.BUILTIN_PRESETS.values()):
            preset.add(p.id, i, p.label, p.note)
        preset.add("recipe", len(sns.BUILTIN_PRESETS), "レシピで決める（JSON）",
                   "公式の数字がない SNS は、自分で JSON に書きます")
        procedure.add_choice_argument("preset", "SNS と場所", None, preset, "instagram-stories-ad",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("recipe-file", "レシピのファイル（JSON）", None,
                                    Gimp.FileChooserAction.OPEN, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("preset-id", "レシピの中の id（1つだけなら空でよい）", None,
                                      "", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（確かめるとき）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("fix-orientation", "向きの情報があれば、先に回す", None,
                                       True, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(SafeArea.__gtype__, sys.argv)
