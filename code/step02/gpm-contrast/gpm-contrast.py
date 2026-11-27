#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-19：文字と背景のコントラスト比チェック（WCAG 2.2 の式）

すること
- 見えているテキストレイヤーごとに、文字の色と、文字の下の背景（そのレイヤーを隠して重ねた色）の比を出す
- 背景が一色でなければ、画素ごとの比のうち、いちばん悪い値で判定する（WCAG の F83）。悪いほうの 1% を除いた値は参考に並べる
- 大きい文字かどうかは、画面に表示したときの大きさ（表示する幅を入れたとき）で決める
- 結果の見本（合格は緑・不足は赤・要確認は橙の枠）を新しい画像で作る。フォルダを選べば CSV も書く

セキュリティと決まり
- 元の画像は変えない。複製で計算する（T05）
- 「合格」は計算上の比で、読みやすさの保証ではない。結果の文に毎回書く（T17）
- CSV は、選んだフォルダの直下に「名前-contrast.csv」。同じ名前は「 (2)」。数式に見える文字は無効にする（T04・T05）
- AI は使わない。ネットにつながない。外部コマンドを呼ばない
"""
import sys
from collections import Counter
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
gi.require_version('Babl', '0.1')
from gi.repository import Gimp, Gegl, Babl, GLib, GObject

from gpm_core import contrast, export, gimp_io, report

PLUG_IN_PROC = "plug-in-gpm-contrast"
PLUG_IN_BINARY = "gpm-contrast"
COLORS = {"ok": "#1E9E3E", "bad": "#E01E1E", "hold": "#F08C00"}


def text_color(layer):
    return tuple(layer.get_color().get_bytes(Babl.format("R'G'B' u8")).get_data()[:3])


def size_px(image, layer):
    value, unit = layer.get_font_size()
    if unit == Gimp.Unit.pixel():
        return float(value)
    _ok, _xres, yres = image.get_resolution()
    return float(value) * yres / unit.get_factor()          # pt などは、画像の解像度で px にする


def background(image, index, box):
    """index 番目のレイヤー（walk_all_layers の順）を隠して重ねた色を、box の中で数える（白の上）。

    いちばん悪い値を見落とさないよう、間引かずに全部の画素を色ごとに数える。
    """
    dup = image.duplicate()
    try:
        gimp_io.walk_all_layers(dup)[index][0].set_visible(False)
        gimp_io.flatten_onto(dup, "#FFFFFF")
        x, y, w, h = box
        data = bytes(dup.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "R'G'B' u8",
                                                          Gegl.AbyssPolicy.CLAMP))
    finally:
        dup.delete()
    counts = Counter(data[i:i + 3] for i in range(0, len(data), 3))
    return {tuple(c): n for c, n in counts.items()}


def glyph_box(image, index):
    dup = image.duplicate()
    try:
        return gimp_io.content_bounds(dup, gimp_io.walk_all_layers(dup)[index][0])
    finally:
        dup.delete()


def check_all(image, level, show_w):
    results, boxes = [], []
    texts = [(i, l) for i, (l, shown) in enumerate(gimp_io.walk_all_layers(image)) if shown and l.is_text_layer()]
    if not texts:
        raise ValueError("見えている文字のレイヤーがありません")
    if len(texts) > contrast.MAX_TEXTS:
        raise ValueError(f"文字のレイヤーは {contrast.MAX_TEXTS} 個までです（{len(texts)} 個あります）")
    for i, (index, layer) in enumerate(texts):
        gimp_io.progress(i, len(texts), f"コントラスト比 {i + 1}/{len(texts)}")
        box = glyph_box(image, index)
        if box is None:
            continue
        name = contrast.name_of(layer.get_text() or layer.get_name())
        px = contrast.css_px(size_px(image, layer), image.get_width(), show_w)
        note = contrast.layer_note(layer.get_opacity(), layer.get_mode() == Gimp.LayerMode.NORMAL)
        res = contrast.judge(name, text_color(layer), background(image, index, box), px,
                             contrast.is_bold(layer.get_font().get_name()), level, note)
        results.append(res)
        boxes.append((box, "ok" if res.ok else ("hold" if res.note else "bad")))
    gimp_io.progress(1, 1, "コントラスト比 完了")
    return results, boxes


def marked(image, boxes):
    """見えている状態のコピーに、枠を描いた新しい画像。"""
    res = gimp_io.visible_copy(image, "jpeg")
    try:
        res.undo_disable()
        t = max(3, round(max(res.get_width(), res.get_height()) / 300))
        for (x, y, w, h), kind in boxes:
            x, y, w, h = x - t - 2, y - t - 2, w + 2 * t + 4, h + 2 * t + 4
            for rx, ry, rw, rh in ((x, y, w, t), (x, y + h - t, w, t), (x, y, t, h), (x + w - t, y, t, h)):
                gimp_io.add_rect_layer(res, None, kind, rx, ry, rw, rh, COLORS[kind])
        res.undo_enable()
    except Exception:
        res.delete()
        raise
    return res


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "コントラスト比チェック",
                                   ["level", "show-width", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        level = g("level")
        contrast.need(level, False)
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        if out_dir is not None:
            out_dir = export.check_out_dir(out_dir)
        results, boxes = check_all(image, level, g("show-width"))
        preview = marked(image, boxes)
    except Exception as ex:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    saved = []
    if out_dir is not None:
        src = gimp_io.source_path(image)
        path = export.reserve_output(out_dir, f"{src.stem if src else 'image'}-contrast.csv")
        try:
            rows = contrast.csv_rows(results, level)
            report.write_report(path, rows[0], rows[1:])
            saved.append(path.name)
        except Exception as ex:
            export.release_output(path)
            preview.delete()
            return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                               GLib.Error(gimp_io.short_error(ex)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(preview)
    found = contrast.notes(results)
    lines = [contrast.summary(results) + "。元の画像は変えていません"] + [contrast.line(r, level) for r in results]
    lines += found + [contrast.DISCLAIMER]
    if saved:
        lines.append("書き出し：" + "、".join(saved))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, preview))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, saved))
    return rv


class Contrast(Gimp.PlugIn):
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
        procedure.set_image_types("*")
        procedure.set_menu_label("文字のコントラスト比チェック（WCAG）...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("文字のレイヤーと背景のコントラスト比を、WCAG 2.2 の式で計算します",
                                    "結果は計算上の比で、読みやすさの保証ではありません。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        level = Gimp.Choice.new()
        level.add("AA", 0, "AA（4.5:1、大きい文字は 3:1）", "")
        level.add("AAA", 1, "AAA（7:1、大きい文字は 4.5:1）", "")
        procedure.add_choice_argument("level", "レベル", None, level, "AA", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("show-width", "画面に表示する幅（CSS px。0 なら画像と同じ）", None, 0, 20000, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "CSV を書き出すフォルダ（選ばなければ書き出さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "枠を描いた見本の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("notes", "知らせ", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "書き出したファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Contrast.__gtype__, sys.argv)
