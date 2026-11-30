#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-21：小さすぎる文字・細すぎる線の警告（スマホで読めるか）

すること
- 「画面に表示する幅」（最初は 375 CSS px）で見たときの、文字の大きさと線の太さを、レイヤーごとに調べる
- 文字は 11px 未満、ふつうの線の太さが 1px 未満で「注意」（どちらもこのツールの目安）
- 結果の見本（大丈夫は緑・注意は赤・要確認は橙の枠）を新しい画像で作る

セキュリティと決まり
- 元の画像は変えない。複製で調べる（T05）。ファイルは書かない
- 「大丈夫」は目安で、読めることの保証ではない。結果の文に毎回書く（T17）
- AI は使わない。ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, GLib, GObject

from gpm_core import gimp_io, legible

PLUG_IN_PROC = "plug-in-gpm-legible"
PLUG_IN_BINARY = "gpm-legible"
COLORS = {"ok": "#1E9E3E", "bad": "#E01E1E", "hold": "#F08C00"}


def size_px(image, layer):
    value, unit = layer.get_font_size()
    if unit == Gimp.Unit.pixel():
        return float(value)
    _ok, _xres, yres = image.get_resolution()
    return float(value) * yres / unit.get_factor()          # pt などは、画像の解像度で px にする


def layer_alpha(image, index):
    """index 番目のレイヤー（walk_all_layers の順）の、中身の四角と、その中の不透明度（0〜255）。"""
    dup = image.duplicate()
    try:
        layer = gimp_io.walk_all_layers(dup)[index][0]
        box = gimp_io.content_bounds(dup, layer)
        if box is None:
            return None, None
        x, y, w, h = box
        if w * h > legible.MAX_PIXELS:
            return box, None
        _ok, ox, oy = layer.get_offsets()
        data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(x - ox, y - oy, w, h), 1.0, "R'G'B'A u8",
                                            Gegl.AbyssPolicy.NONE))
        k = layer.get_opacity() / 100.0
        alpha = bytes(round(a * k) for a in data[3::4])
    finally:
        dup.delete()
    return box, alpha


def check_all(image, show_w):
    k = legible.scale(image.get_width(), show_w)
    W, H = image.get_width(), image.get_height()
    targets = [(i, l) for i, (l, shown) in enumerate(gimp_io.walk_all_layers(image)) if shown and not l.is_group()]
    if not targets:
        raise ValueError("見えているレイヤーがありません")
    if len(targets) > legible.MAX_LAYERS:
        raise ValueError(f"レイヤーは {legible.MAX_LAYERS} 枚までです（{len(targets)} 枚あります）")
    results, boxes, skipped = [], [], []
    for i, (index, layer) in enumerate(targets):
        gimp_io.progress(i, len(targets), f"文字・線の大きさ {i + 1}/{len(targets)}")
        box, alpha = layer_alpha(image, index)
        if box is None:
            continue
        if box == (0, 0, W, H) and not layer.is_text_layer():
            skipped.append(layer.get_name())                # 全面のレイヤー（背景・写真）は調べない
            continue
        text = layer.is_text_layer()
        name = legible.name_of(layer.get_text() or layer.get_name()) if text else legible.name_of(layer.get_name())
        note, ws = "", None
        if alpha is None:
            note = "大きすぎるので、線の太さは調べていません"
        else:
            ws = legible.widths(alpha, box[2], box[3])
        res = legible.judge(name, "文字" if text else "絵", k, size_px(image, layer) if text else None, ws, note)
        results.append(res)
        boxes.append((box, "ok" if res.ok else ("bad" if (res.small or res.thin_bad) else "hold")))
    gimp_io.progress(1, 1, "文字・線の大きさ 完了")
    if not results:
        raise ValueError("調べる文字や絵のレイヤーがありません（画像の全面をおおうレイヤーは、背景とみなします）")
    return results, boxes, skipped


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
        if not gimp_io.show_dialog(procedure, config, "文字・線の大きさチェック", ["show-width"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    show_w = config.get_property("show-width")
    try:
        legible.check_show(show_w)
        results, boxes, skipped = check_all(image, show_w)
        preview = marked(image, boxes)
    except Exception as ex:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(preview)
    lines = [legible.summary(results, show_w)] + [legible.line(r) for r in results]
    if skipped:
        lines.append("全面のレイヤー（" + "・".join(skipped) + "）は、背景とみなして調べていません")
    px = legible.need_image_px(image.get_width(), show_w)
    lines.append(f"この幅で 11px の文字にするには、画像の中で {px}px 以上が要ります")
    lines.append(legible.DISCLAIMER)
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, preview))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Legible(Gimp.PlugIn):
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
        procedure.set_menu_label("小さすぎる文字・細すぎる線のチェック...")
        procedure.add_menu_path("<Image>/Image/GPM")
        procedure.set_documentation("スマホなどで縮めて見たときに、小さすぎる文字や細すぎる線がないかを調べます",
                                    "結果は目安で、読めることの保証ではありません。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_int_argument("show-width", "画面に表示する幅（CSS px。0 なら画像と同じ）", None,
                                   legible.MIN_SHOW, legible.MAX_SHOW, 375, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "枠を描いた見本の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Legible.__gtype__, sys.argv)
