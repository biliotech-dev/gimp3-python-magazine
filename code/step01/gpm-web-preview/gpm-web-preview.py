#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-17：Web 用プレビュー比較（品質ごとの容量と見た目を、1枚の画像で見比べる）

すること
- 開いている画像の「見えている状態」をコピーして使う（元の画像は変えない）
- 決めた品質（例：90, 75, 60）で、JPEG と WebP に実際に書き出す
  （品質の数字は形式ごとの目盛り。JPEG の品質は GIMP 独自の目盛りで、ほかのソフトの同じ数字とは限らない）
- 書き出したファイルの大きさを測り、読み直して、元との差（PSNR・いちばん大きい差）を数える
- 同じ場所を拡大して並べた「見比べ用の画像」を作る（場所は選択範囲の真ん中。なければ画像の真ん中）
- 保存先を選ぶと、書き出したファイルと、結果の一覧（CSV）と、見比べ用の画像（PNG）を残す

セキュリティと決まり
- 開いている画像は変えない（選択範囲も、読むだけ）
- 品質は「数字とくぎり」だけを読む。eval しない。6個まで（T07・T03）
- 画像の大きさは作る前に確かめる（T03）。読み直すときも大きさを確かめてから開く
- 保存先を選ばないときは、一時フォルダに書いて、終わったら消す
- 保存先を選んだときは、その直下に、上書きせずに書く。メタデータは入れない（T04・T05・T09）
- 一覧（CSV）は式として動かないようにする
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import compare, export, gimp_io, layout
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-web-preview"
PLUG_IN_BINARY = "gpm-web-preview"
REPORT_NAME = "gpm-web-preview-report.csv"
FORMATS = {"both": ["jpeg", "webp"], "jpeg": ["jpeg"], "webp": ["webp"]}
LABEL_H = 28


def rgb_bytes(img, box=None):
    """1枚にまとめた画像の画素（R'G'B' 1色1バイト）。box (x, y, w, h) があれば、その部分だけ。"""
    x, y, w, h = box if box else (0, 0, img.get_width(), img.get_height())
    layer = img.get_layers()[0]
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "R'G'B' u8",
                                        Gegl.AbyssPolicy.NONE))


def selection_box(image):
    """選択範囲の四角 (x, y, w, h)。なければ None。選択範囲は読むだけで変えない。"""
    ok, non_empty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
    if not non_empty:
        return None
    return x1, y1, x2 - x1, y2 - y1


def scaled_box(box, sx, sy):
    if box is None:
        return None
    x, y, w, h = box
    return int(x * sx), int(y * sy), max(1, int(w * sx)), max(1, int(h * sy))


def make_sheet(tiles, box, zoom):
    """tiles [(見出し, 画素)] を、拡大して並べた新しい画像にする。"""
    bw, bh = box[2], box[3]
    cw, ch = bw * zoom, bh * zoom
    grid = layout.grid_layout(len(tiles), min(4, len(tiles)), cw, ch, gap=16, margin=24,
                              label_height=LABEL_H)
    sheet = Gimp.Image.new(grid.sheet_width, grid.sheet_height, Gimp.ImageBaseType.RGB)
    try:
        sheet.undo_disable()
        bg = Gimp.Layer.new(sheet, "下地", grid.sheet_width, grid.sheet_height, Gimp.ImageType.RGB_IMAGE,
                            100, Gimp.LayerMode.NORMAL)
        sheet.insert_layer(bg, None, 0)
        bg.fill(Gimp.FillType.WHITE)
        font = Gimp.context_get_font()          # いま選ばれているフォント。フォントは同梱しない
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)   # 拡大でにじませない（1-16）
            Gimp.context_set_foreground(Gegl.Color.new("#000000"))
            for (label, data), (cx, cy) in zip(tiles, grid.cells):
                layer = Gimp.Layer.new(sheet, label, bw, bh, Gimp.ImageType.RGB_IMAGE, 100,
                                       Gimp.LayerMode.NORMAL)
                sheet.insert_layer(layer, None, 0)
                buf = layer.get_buffer()
                buf.set(Gegl.Rectangle.new(0, 0, bw, bh), "R'G'B' u8", data)
                buf.flush()
                layer.scale(cw, ch, False)
                layer.set_offsets(cx, cy + LABEL_H)
                text = Gimp.TextLayer.new(sheet, label, font, 14.0, Gimp.Unit.pixel())
                sheet.insert_layer(text, None, 0)
                text.set_offsets(cx, cy + 4)
        finally:
            Gimp.context_pop()
        sheet.undo_enable()
        return sheet
    except Exception:
        sheet.delete()
        raise


def make_previews(image, formats, qualities_text, long_edge, box_size, zoom, out_dir):
    qualities = compare.parse_quality_list(qualities_text)
    fmts = FORMATS[formats]
    if not 1 <= zoom <= 4:
        raise ValueError("拡大は 1〜4 倍です")
    if long_edge and not 16 <= long_edge <= 10000:
        raise ValueError("長い辺は 0（そのまま）か、16〜10000px です")
    sel = selection_box(image)
    src = gimp_io.source_path(image)
    stem = src.stem if src else "preview"
    base = gimp_io.visible_copy(image, "png")
    opened = [base]
    tmp = None
    try:
        base.undo_disable()
        w0, h0 = base.get_width(), base.get_height()
        w, h = layout.fit_long_edge(w0, h0, long_edge)          # 縮めるだけ。大きくはしない
        gimp_io.scale_to(base, w, h)
        box = compare.compare_box(w, h, box_size, scaled_box(sel, w / w0, h / h0))
        ref_img = base.duplicate()
        opened.append(ref_img)
        gimp_io.flatten_onto(ref_img, "#FFFFFF")                # 比べるときは、透明を白にそろえる
        ref = rgb_bytes(ref_img)
        tiles = [("元の画像（書き出す前）", rgb_bytes(ref_img, box))]
        if out_dir is not None:
            folder = export.check_out_dir(out_dir)
        else:
            tmp = tempfile.TemporaryDirectory(prefix="gpm-web-preview-")
            folder = Path(tmp.name)
        rows = []
        n, total = 0, len(fmts) * len(qualities)
        for fmt in fmts:
            for q in qualities:
                gimp_io.progress(n, total, f"書き出し {n + 1}/{total}")
                n += 1
                out = export.reserve_output(folder, export.output_name(Path(stem), fmt, f"-q{q}"))
                work = base.duplicate()
                try:
                    if fmt == "jpeg":
                        gimp_io.flatten_onto(work, "#FFFFFF")
                    gimp_io.export_image(work, out, fmt, q)
                except Exception:
                    export.release_output(out)
                    raise
                finally:
                    work.delete()
                size = out.stat().st_size
                back, _info = gimp_io.open_checked(out)
                opened.append(back)
                gimp_io.to_rgb(back)
                gimp_io.flatten_onto(back, "#FFFFFF")
                if (back.get_width(), back.get_height()) != (w, h):
                    raise ValueError("読み直した画像の大きさが違います")
                px = rgb_bytes(back)
                p, md = compare.psnr(ref, px), compare.max_difference(ref, px)
                name = "JPEG" if fmt == "jpeg" else "WebP"
                label = f"{name} 品質{q}・{compare.size_text(size)}・{compare.psnr_text(p)}"
                tiles.append((label, rgb_bytes(back, box)))
                rows.append([name, q, out.name if tmp is None else "（一時ファイル・消した）", size,
                             compare.size_text(size), compare.psnr_text(p), md])
                back.delete()
                opened.remove(back)
        gimp_io.progress(total, total, "書き出し 完了")
        sheet = make_sheet(tiles, box, zoom)
        sheet_out = report = None
        if tmp is None:
            try:
                sheet_out = export.reserve_output(folder, export.output_name(Path(stem), "png", "-compare"))
                flat = sheet.duplicate()
                try:
                    gimp_io.flatten_onto(flat, "#FFFFFF")
                    gimp_io.export_image(flat, sheet_out, "png")
                finally:
                    flat.delete()
                report = export.reserve_output(folder, REPORT_NAME)
                write_report(report, ["形式", "品質", "ファイル", "バイト", "大きさ", "元との差（PSNR）",
                                      "いちばん大きい差（0〜255）"], rows)
            except Exception:
                sheet.delete()
                raise
        return sheet, rows, (w, h), box, report
    finally:
        for im in opened:
            im.delete()
        if tmp is not None:
            tmp.cleanup()


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "Web 用プレビュー比較",
                                   ["formats", "qualities", "long-edge", "box-size", "zoom", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        sheet, rows, size, box, report = make_previews(
            image, config.get_property("formats"), config.get_property("qualities"),
            config.get_property("long-edge"), config.get_property("box-size"), config.get_property("zoom"),
            gimp_io.gfile_to_path(config.get_property("output-folder")))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(sheet)
    Gimp.message(f"{len(rows)} 通りで書き出して比べました（{size[0]}x{size[1]}）"
                 + (f"。結果の一覧：{report.name}" if report else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, sheet))
    return rv


class WebPreview(Gimp.PlugIn):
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
        procedure.set_menu_label("Web 用プレビュー比較...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("品質を変えて JPEG・WebP に書き出し、容量と見た目を1枚で見比べます",
                                    "開いている画像は変えません。保存先を選ばなければ、一時フォルダに書いて消します。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        fmt = Gimp.Choice.new()
        fmt.add("both", 0, "JPEG と WebP", "")
        fmt.add("jpeg", 1, "JPEG だけ", "")
        fmt.add("webp", 2, "WebP だけ", "")
        procedure.add_choice_argument("formats", "比べる形式", None, fmt, "both", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("qualities", "品質（1〜100、6個まで）", None, "90, 75, 60",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("long-edge", "長い辺（px。0 ならそのまま。縮めるだけ）", None, 0, 10000, 0,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("box-size", "見比べる場所の大きさ（px）", None, 16, 400, 160,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("zoom", "見比べるときの拡大（倍）", None, 1, 4, 2,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先（空なら残さない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "見比べ用の画像", None, False, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(WebPreview.__gtype__, sys.argv)
