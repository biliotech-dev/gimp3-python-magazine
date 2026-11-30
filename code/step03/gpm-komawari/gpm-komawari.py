#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-44：漫画のコマ割り（CLIP STUDIO PAINT の漫画原稿の新規作成と「コマ枠」の代わり）

すること
- 投稿用（B4 の原稿用紙・仕上がり 220×310mm）か、B4・B5・A4 の本の新しい画像を、塗り足し（裁ち落とし）を含めた大きさで作り、解像度を画像に記録する
- 仕上がりと基本枠（内枠）に、ガイドを引く。投稿用は、塗り足しの外の線にも引く
- 「段ごとのコマの数」から、コマの枠線を「枠線」のレイヤーに引く。枠線はコマの内側に引くので、コマの間隔は決めた mm のまま
- コマの番号は、右から左・上から下（日本の右綴じの漫画）。コマごとに、枠線の内側をチャンネル（保存した選択範囲）にする

決まり
- AI ではない。ネット・外部コマンドは使わない。ファイルは書かない。開いている画像は変えない
- 数はすべて範囲を決めて受け取り、作る前に画像の大きさの上限を確かめる（T03）
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, komawari, paper

PROC = "plug-in-gpm-komawari"
PLUG_IN_BINARY = "gpm-komawari"
FIELDS = ["paper", "dpi", "rows", "heights", "direction", "bleed-mm", "side-gap-mm", "tier-gap-mm", "line-mm"]


def fill_rects(img, layer, rects):
    Gimp.Selection.none(img)
    for r in rects:
        img.select_rectangle(Gimp.ChannelOps.ADD, r.x, r.y, r.w, r.h)
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new("#000000"))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()
    Gimp.Selection.none(img)


def make(pl):
    img = Gimp.Image.new(pl.width, pl.height, Gimp.ImageBaseType.RGB)
    try:
        img.undo_disable()
        img.set_resolution(pl.dpi, pl.dpi)          # これがないと、印刷の大きさが変わる（失敗3）
        img.set_unit(Gimp.Unit.mm())
        base = Gimp.Layer.new(img, "用紙", pl.width, pl.height, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(base, None, 0)
        base.fill(Gimp.FillType.WHITE)
        frames = Gimp.Layer.new(img, "枠線", pl.width, pl.height, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
        img.insert_layer(frames, None, 0)
        frames.fill(Gimp.FillType.TRANSPARENT)
        rects = []
        for p in pl.panels:
            rects += komawari.ring(p, pl.line)
        fill_rects(img, frames, rects)
        for p in reversed(pl.panels):              # 上から コマ 1、コマ 2 … の順に並ぶように
            r = komawari.inside(p, pl.line)
            img.select_rectangle(Gimp.ChannelOps.REPLACE, r.x, r.y, r.w, r.h)
            ch = Gimp.Selection.save(img)
            ch.set_name(komawari.channel_name(p))
            ch.set_visible(False)
        Gimp.Selection.none(img)
        boxes = (pl.trim, pl.inner) if pl.bleed_box == paper.Rect(0, 0, pl.width, pl.height) else (pl.bleed_box, pl.trim, pl.inner)
        for r in boxes:
            img.add_vguide(r.x)
            img.add_vguide(r.x + r.w)
            img.add_hguide(r.y)
            img.add_hguide(r.y + r.h)
        img.set_selected_layers([frames])
        img.undo_enable()
        return img
    except Exception:
        img.delete()
        raise


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "漫画のコマ割り", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        key, bleed = g("paper"), g("bleed-mm")
        pl = komawari.plan(key, g("dpi"), g("rows"), g("heights"), bleed, g("side-gap-mm"), g("tier-gap-mm"),
                           g("line-mm"), rtl=g("direction") == "rtl")
        img = make(pl)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    side, tier = komawari.gaps(pl)
    mm = lambda v: f"{komawari.mm_of(v, pl.dpi):.1f}mm"
    lines = [komawari.summary(key, pl, bleed),
             f"枠線は {pl.line}px（{mm(pl.line)}）で、コマの内側に引きました。"
             f"左右の間隔 {', '.join(sorted({mm(v) for v in side})) or 'なし'}・段の間隔 {', '.join(sorted({mm(v) for v in tier})) or 'なし'}",
             "チャンネルの「コマ 1（1 段目）」などを選択範囲にすると、そのコマの枠線の内側だけに描けます。"
             + ("ガイドは、外側から塗り足し（10mm）・仕上がり・基本枠です。投稿用では、塗り足しの欄は使いません"
                if key == "toukou" else "ガイドは、外側が仕上がり、内側が基本枠です")]
    lines += list(pl.notes)
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(img)
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, img))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Komawari(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_IMAGE)
        procedure.set_menu_label("漫画のコマ割り（新しい原稿）...")
        procedure.add_menu_path("<Image>/File/GPM")         # 新しい画像を作るツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("塗り足しつきの漫画原稿を作り、コマの枠線と、コマごとの選択範囲を作ります",
                                    "コマの番号は右から左・上から下。開いている画像は変えません。ファイルは書きません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        sizes = Gimp.Choice.new()
        for i, k in enumerate(komawari.PAPER_KEYS):
            w, h = komawari.INNER[k]
            sizes.add(k, i, f"{komawari.LABELS[k]}（基本枠 {w:g}×{h:g}mm）", "")
        procedure.add_choice_argument("paper", "原稿の形", None, sizes, "b5", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("dpi", "解像度（dpi）", None, paper.MIN_DPI, paper.MAX_DPI, 600, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("rows", "段ごとのコマの数（上の段から。例 1,2,2）", None, "1,2,2", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("heights", "段の高さの比（空なら同じ高さ。例 2,1,1）", None, "", GObject.ParamFlags.READWRITE)
        d = Gimp.Choice.new()
        d.add("rtl", 0, "右から左（日本の漫画）", "")
        d.add("ltr", 1, "左から右（横書きの本）", "")
        procedure.add_choice_argument("direction", "読む向き", None, d, "rtl", GObject.ParamFlags.READWRITE)
        for key, label, rng in (("bleed-mm", "塗り足し（mm。投稿用では使わない）", komawari.BLEED),
                                ("side-gap-mm", "左右のコマの間隔（mm）", komawari.SIDE_GAP),
                                ("tier-gap-mm", "段の間隔（mm）", komawari.TIER_GAP),
                                ("line-mm", "枠線の太さ（mm）", komawari.LINE)):
            procedure.add_double_argument(key, label, None, rng[0], rng[1], rng[2], GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("new-image", "作った画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Komawari.__gtype__, sys.argv)
