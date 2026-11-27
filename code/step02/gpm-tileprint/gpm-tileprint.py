#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-12：掲示物の分割印刷（A4 タイル＋のりしろ）

すること
- 開いている画像（見えている状態）を、A3〜A1・B2 の仕上がりに合わせて、A4（または A3）の紙に分ける
- 紙ごとに、のりしろ（右と下の帯。うすい灰色）、切る線と合わせる線、番号「行-列 / 全枚数」を入れる
- 最初は「試し運転」：分け方の図（どこで分けるか・番号）だけを新しい画像で見せる。PDF は作らない
- 試し運転を切ると、選んだフォルダに、ページが 1-1, 1-2, … の順に並んだ PDF を 1 つ書き出す

セキュリティと決まり
- 元の画像は変えない（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前があれば「(2)」をつけ、上書きしない（T04・T05）
- PDF には、画像のメタデータを入れない。PDF には、作ったソフト（cairo）と作った日時が入る（T09）
- 枚数に上限（64 枚まで）、画像の縦横 8000px まで（T03）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, Gio, GLib, GObject

from gpm_core import export, gimp_io, paper, tileprint

PLUG_IN_PROC = "plug-in-gpm-tileprint"
PLUG_IN_BINARY = "gpm-tileprint"
GLUE = "#9E9E9E"
LINE = "#424242"
PREVIEW_W = 1200


def fill_rect(img, layer, x, y, w, h, color):
    if w <= 0 or h <= 0:
        return
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)


def new_layer(img, name, w, h, opacity=100.0):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, opacity, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    return layer


def put_text(img, text, size_px, x, y, w, h):
    """(x, y, w, h) の帯の中の左寄せ・上下真ん中に、黒い字を置く。"""
    t = Gimp.TextLayer.new(img, text, Gimp.context_get_font(), float(size_px), Gimp.Unit.pixel())  # フォントは同梱しない
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#000000"))
    t.set_offsets(int(x + size_px * 0.5), int(y + (h - t.get_height()) / 2))
    return t


def part_layer(src, page, plan, tile, dpi):
    """tile の中の画像の部分を、元の画素から切り出して、紙の上の位置に置く。"""
    if tile.image is None:
        return
    f = dpi / 25.4
    k = src.get_width() / plan.image.w                       # 1mm あたりの、元の画像の px
    b = tile.image
    x0 = max(0, int((b.x - plan.image.x) * k))
    y0 = max(0, int((b.y - plan.image.y) * k))
    x1 = min(src.get_width(), int((b.x + b.w - plan.image.x) * k + 0.999) + 1)
    y1 = min(src.get_height(), int((b.y + b.h - plan.image.y) * k + 0.999) + 1)
    part = src.duplicate()
    try:
        part.crop(x1 - x0, y1 - y0, x0, y0)
        layer = Gimp.Layer.new_from_drawable(part.get_layers()[0], page)
        page.insert_layer(layer, None, 0)
        layer.add_alpha()                                     # はみ出しを消したところを、透明にするため
        s = f / k                                             # 元の 1px → 紙の上の px
        (left, _), (top, _) = tileprint.spare_px(plan, dpi)      # 余りの px（左右・上下の合計がずれない）
        m0 = paper.px(plan.margin, dpi)
        ox = m0 + left - tileprint.tile_px(plan, tile.col, dpi, plan.sheet[0]) + (plan.image.x + x0 / k) * f
        oy = m0 + top - tileprint.tile_px(plan, tile.row, dpi, plan.sheet[1]) + (plan.image.y + y0 / k) * f
        layer.scale(max(1, round((x1 - x0) * s)), max(1, round((y1 - y0) * s)), False)
        layer.set_offsets(round(ox), round(oy))
        layer.set_name("画像")
    finally:
        part.delete()
    # 紙の「受けもつ範囲」の外にはみ出した分は消す（となりの紙の分）
    m, pw, ph = paper.px(plan.margin, dpi), round(tile.area.w * f), round(tile.area.h * f)
    page.select_rectangle(Gimp.ChannelOps.REPLACE, m, m, pw, ph)
    Gimp.Selection.invert(page)
    layer.edit_clear()


def make_page(src, plan, tile, dpi):
    f = dpi / 25.4
    W, H = paper.px(plan.sheet[0], dpi), paper.px(plan.sheet[1], dpi)
    page = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        page.undo_disable()
        page.set_resolution(dpi, dpi)
        base = Gimp.Layer.new(page, "紙", W, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
        page.insert_layer(base, None, 0)
        base.fill(Gimp.FillType.WHITE)
        part_layer(src, page, plan, tile, dpi)
        m = paper.px(plan.margin, dpi)
        pw, ph = round(tile.area.w * f), round(tile.area.h * f)
        ov = round(plan.overlap * f)
        t = max(1, paper.px(0.3, dpi))
        glue = new_layer(page, "のりしろ", W, H, 35.0)
        lines = new_layer(page, "切る線・合わせる線", W, H)
        if tile.glue_right:
            fill_rect(page, glue, m + pw - ov, m, ov, ph, GLUE)
            fill_rect(page, lines, m + pw - ov, m, t, ph, LINE)          # 合わせる線
        if tile.glue_bottom:
            fill_rect(page, glue, m, m + ph - ov, pw, ov, GLUE)
            fill_rect(page, lines, m, m + ph - ov, pw, t, LINE)
        if tile.col > 0:
            fill_rect(page, lines, m, m, t, ph, LINE)                    # 切る線（左）
        if tile.row > 0:
            fill_rect(page, lines, m, m, pw, t, LINE)                    # 切る線（上）
        Gimp.Selection.none(page)
        size = paper.px(3.5, dpi)
        band = paper.px(tileprint.LABEL_MM, dpi)
        if tile.label_at == "bottom":
            put_text(page, tile.label, size, m, m + ph - ov, pw, ov)
        elif tile.label_at == "right":
            put_text(page, tile.label.split(" ")[0], size, m + pw - ov, m, ov, band)
        elif tile.label_at == "extra_b":
            put_text(page, tile.label, size, m, m + ph - band, pw, band)
        elif tile.label_at == "extra_t":
            put_text(page, tile.label, size, m, m, pw, band)
        elif tile.label_at == "extra_r":
            put_text(page, tile.label, size, m + pw - round(25 * f), m, round(25 * f), band)
        else:
            put_text(page, tile.label, size, m, m + ph, pw, max(size, H - m - ph))
        layer = page.flatten()
        layer.set_name(f"{tile.label}")
        page.undo_enable()
    except Exception:
        page.delete()
        raise
    return page


def make_preview(src, plan):
    """分け方の図：紙を並べた全体（灰色）の真ん中にポスター（白）を置き、紙の受けもつ範囲を赤い枠で重ね、番号を書く。"""
    W, H = plan.poster
    ex, ey = plan.spare
    GW, GH = W + 2 * ex, H + 2 * ey
    f = PREVIEW_W / GW
    ox, oy = ex, ey                                      # 図の中の、ポスターの左上（mm）
    pv = Gimp.Image.new(PREVIEW_W, round(GH * f), Gimp.ImageBaseType.RGB)
    try:
        pv.undo_disable()
        base = Gimp.Layer.new(pv, "紙を並べた全体", PREVIEW_W, round(GH * f), Gimp.ImageType.RGB_IMAGE, 100,
                              Gimp.LayerMode.NORMAL)
        pv.insert_layer(base, None, 0)
        Gimp.context_set_foreground(Gegl.Color.new("#D0D0D0"))
        base.fill(Gimp.FillType.FOREGROUND)
        fill_rect(pv, base, round(ox * f), round(oy * f), round(W * f), round(H * f), "#FFFFFF")
        Gimp.Selection.none(pv)
        layer = Gimp.Layer.new_from_drawable(src.get_layers()[0], pv)
        pv.insert_layer(layer, None, 0)
        layer.scale(max(1, round(plan.image.w * f)), max(1, round(plan.image.h * f)), False)
        layer.set_offsets(round((plan.image.x + ox) * f), round((plan.image.y + oy) * f))
        glue = new_layer(pv, "のりしろ", pv.get_width(), pv.get_height(), 35.0)
        marks = new_layer(pv, "紙の枠", pv.get_width(), pv.get_height())
        for tl in plan.tiles:
            a = tl.area
            x, y, w, h = round((a.x + ox) * f), round((a.y + oy) * f), round(a.w * f), round(a.h * f)
            o = round(plan.overlap * f)
            if tl.glue_right:
                fill_rect(pv, glue, x + w - o, y, o, h, GLUE)
            if tl.glue_bottom:
                fill_rect(pv, glue, x, y + h - o, w, o, GLUE)
            pv.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
            pv.select_rectangle(Gimp.ChannelOps.SUBTRACT, x + 2, y + 2, w - 4, h - 4)
            Gimp.context_set_foreground(Gegl.Color.new("#E53935"))
            marks.edit_fill(Gimp.FillType.FOREGROUND)
            Gimp.Selection.none(pv)
            t = put_text(pv, tl.label.split(" ")[0], 22, x + 4, y + 4, w, 40)
            t.set_offsets(x + 10, y + 8)
        Gimp.Selection.none(pv)
        out = pv.flatten()
        out.set_name(tileprint.describe(plan))
        pv.undo_enable()
    except Exception:
        pv.delete()
        raise
    return pv


def write_pdf(pages, out_dir, name):
    out = Path(out_dir)
    if out.is_symlink() or not out.is_dir():
        raise ValueError("保存先のフォルダが見つかりません（リンクは使えません）")
    path = export.reserve_output(out, export.output_name(name or "poster", "pdf"))
    try:
        for p in pages:
            gimp_io.strip_metadata(p)
        proc = Gimp.get_pdb().lookup_procedure("file-pdf-export-multi")
        cfg = proc.create_config()
        cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
        cfg.set_core_object_array("images", pages)
        cfg.set_property("uri", Gio.File.new_for_path(str(path)).get_uri())
        cfg.set_property("fill-background-color", True)
        if proc.run(cfg).index(0) != Gimp.PDBStatusType.SUCCESS:
            raise RuntimeError("PDF の書き出しに失敗しました")
    except Exception:
        export.release_output(path)
        raise
    return path


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "掲示物の分割印刷",
                                   ["poster", "sheet", "orientation", "overlap", "margin", "dpi",
                                    "output-folder", "pdf-name", "dry-run"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    dry = config.get_property("dry-run")
    pages, preview, path = [], None, None
    try:
        dpi = int(config.get_property("dpi"))
        if dpi not in tileprint.DPIS:
            raise ValueError("紙の上の解像度が正しくありません")
        src = gimp_io.visible_copy(image, "jpeg")              # 透明なところは白にする。メタデータなし
        try:
            plan = tileprint.make_plan(src.get_width(), src.get_height(), config.get_property("poster"),
                                       config.get_property("sheet"), config.get_property("orientation"),
                                       config.get_property("overlap"), config.get_property("margin"))
            Gimp.context_push()                            # 塗る色を変えても、使う人の設定は戻す
            try:
                preview = make_preview(src, plan)
            finally:
                Gimp.context_pop()
            if not dry:
                out_dir = gimp_io.gfile_to_path(config.get_property("output-folder"))
                if out_dir is None:
                    raise ValueError("PDF を書き出すフォルダを選んでください")
                Gimp.context_push()
                try:
                    for tile in plan.tiles:                        # 1-1, 1-2, … の順（PDF のページの順）
                        pages.append(make_page(src, plan, tile, dpi))
                finally:
                    Gimp.context_pop()
                path = write_pdf(pages, out_dir, config.get_property("pdf-name"))
        finally:
            src.delete()
            for p in pages:
                p.delete()
    except Exception as e:
        if preview is not None:
            preview.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(preview)
    lines = ["掲示物の分割印刷：" + tileprint.describe(plan) + "。元の画像は変えていません"]
    lines += tileprint.notes(plan)
    lines.append(f"書き出し：{path.name}（{plan.pages} ページ。メタデータなし）" if path else
                 "試し運転なので、分け方の図だけを作りました（PDF は作っていません）")
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, preview))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, plan.pages))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, plan.rows))
    rv.insert(4, GObject.Value(GObject.TYPE_INT, plan.cols))
    rv.insert(5, GObject.Value(GObject.TYPE_DOUBLE, plan.image_dpi))
    rv.insert(6, GObject.Value(GObject.TYPE_STRING, path.name if path else ""))
    return rv


class TilePrint(Gimp.PlugIn):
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
        procedure.set_menu_label("掲示物の分割印刷（A4 タイル＋のりしろ）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("大きな掲示物を、のりしろと番号のついた A4 の紙に分けて、PDF にします",
                                    "最初は試し運転で、分け方の図だけを作ります。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        poster = Gimp.Choice.new()
        for i, (key, (label, w, h)) in enumerate(tileprint.POSTERS.items()):
            poster.add(key, i, f"{label}（{w:g}x{h:g}mm）", "")
        procedure.add_choice_argument("poster", "仕上がりの大きさ", None, poster, "a2", GObject.ParamFlags.READWRITE)
        sheet = Gimp.Choice.new()
        for i, (key, (label, w, h)) in enumerate(tileprint.SHEETS.items()):
            sheet.add(key, i, label, "")
        procedure.add_choice_argument("sheet", "印刷する紙", None, sheet, "a4", GObject.ParamFlags.READWRITE)
        orient = Gimp.Choice.new()
        for i, (key, label) in enumerate([("auto", "枚数が少ないほう"), ("portrait", "縦"), ("landscape", "横")]):
            orient.add(key, i, label, "")
        procedure.add_choice_argument("orientation", "紙の向き", None, orient, "auto", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("overlap", "のりしろ（mm）", None, 0.0, 30.0, 10.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("margin", "プリンターの余白（mm）", None, 0.0, 20.0, 5.0,
                                      GObject.ParamFlags.READWRITE)
        dpi = Gimp.Choice.new()
        for i, v in enumerate(tileprint.DPIS):
            dpi.add(str(v), i, f"{v}dpi", "")
        procedure.add_choice_argument("dpi", "紙の上の解像度", None, dpi, "200", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "PDF を書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("pdf-name", "PDF の名前", None, "poster", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（分け方の図だけ。PDF は作らない）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "分け方の図", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("pages", "枚数", None, 0, 1000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("rows", "行の数", None, 0, 1000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("cols", "列の数", None, 0, 1000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_double_return_value("image-dpi", "画像の細かさ（dpi）", None, 0.0, 100000.0, 0.0,
                                          GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("pdf", "書き出した PDF の名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(TilePrint.__gtype__, sys.argv)
