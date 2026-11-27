#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-22：名刺・カードの面付け（A4 に 10 面など）

すること
- 開いている画像（見えている状態）を 1 枚のカードとして、A4・B5・A3 の紙に並べる（最初は 91×55mm を A4 に 10 面）
- 縦長の絵を横長の枠に入れるときは 90 度回す。縦横の比が違えば、のばさずに収める
- 紙のふちとカードの間に、切る位置のしるし（トンボ）と、100% で印刷したか確かめる 50mm の線を引く
- 内側の余白（最初は 3mm）より外にかかる文字、粗い絵、プリンターの余白にかかるカードを知らせる
- 最初は「試し運転」：並べ方の見本だけを新しい画像で見せる。PDF は作らない
- 試し運転を切ると、選んだフォルダに PDF を 1 つ書き出す

セキュリティと決まり
- 元の画像は変えない（T05）
- 書き出しは、選んだフォルダの直下だけ。同じ名前があれば「 (2)」をつけ、上書きしない（T04・T05）
- PDF には、画像のメタデータを入れない
- 1 枚の紙に 100 枚まで。ネットにつながない。外部コマンドを呼ばない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, Gio, GLib, GObject

from gpm_core import export, gimp_io, imposition, paper

PLUG_IN_PROC = "plug-in-gpm-cardsheet"
PLUG_IN_BINARY = "gpm-cardsheet"
PREVIEW_DPI = 72
MARK = "#000000"
SHADE = "#F3C6C6"


def text_boxes(image):
    """見えている文字のレイヤーの、(名前, 色のついた範囲) の並び。複製で読む。"""
    out = []
    dup = image.duplicate()
    try:
        for layer, shown in gimp_io.walk_all_layers(dup):
            if shown and layer.is_text_layer():
                box = gimp_io.content_bounds(dup, layer)
                if box is not None:
                    out.append((" ".join((layer.get_text() or layer.get_name()).split())[:20], box))
    finally:
        dup.delete()
    return out


def make_page(card, plan, dpi, preview=False):
    """紙 1 枚の画像。card は回したあとの、平らな 1 枚の絵（呼んだ側で消す）。"""
    W, H = imposition.page_px(plan, dpi) if not preview else (paper.px(plan.sheet[0], dpi), paper.px(plan.sheet[1], dpi))
    page = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        page.undo_disable()
        page.set_resolution(dpi, dpi)                        # これがないと、PDF の紙の大きさが変わる（失敗3）
        gimp_io.add_rect_layer(page, None, "紙", 0, 0, W, H, "#FFFFFF")
        if preview:                                          # プリンターの余白を、うすい赤で見せる
            m = paper.px(plan.printer_margin, dpi)
            for x, y, w, h in ((0, 0, W, m), (0, H - m, W, m), (0, 0, m, H), (W - m, 0, m, H)):
                if w > 0 and h > 0:
                    gimp_io.add_rect_layer(page, None, "プリンターの余白", x, y, w, h, SHADE)
        src = card.get_layers()[0]
        for i, slot in enumerate(plan.slots):
            x, y, w, h = imposition.slot_px(slot, dpi)
            px_, py_, pw, ph = imposition.placed(card.get_width(), card.get_height(), w, h)
            layer = Gimp.Layer.new_from_drawable(src, page)
            page.insert_layer(layer, None, 0)
            layer.scale(pw, ph, False)
            layer.set_offsets(x + px_, y + py_)
            layer.set_name(f"カード {i + 1}")
        t = max(1, paper.px(0.1, dpi))
        for x0, y0, x1, y1 in imposition.marks(plan):
            a, b = paper.px(min(x0, x1), dpi), paper.px(min(y0, y1), dpi)
            w, h = max(t, paper.px(abs(x1 - x0), dpi)), max(t, paper.px(abs(y1 - y0), dpi))
            gimp_io.add_rect_layer(page, None, "トンボ", a - (t // 2 if w == t else 0), b - (t // 2 if h == t else 0),
                                   w, h, MARK)
        bar = imposition.scale_bar(plan)
        if bar:
            x, y, length = bar
            bt, tick = max(1, paper.px(0.3, dpi)), max(2, paper.px(2.0, dpi))
            a, b, n = paper.px(x, dpi), paper.px(y, dpi), paper.px(length, dpi)
            gimp_io.add_rect_layer(page, None, "50mm の線", a, b, n, bt, MARK)
            for e in (a, a + n - bt):
                gimp_io.add_rect_layer(page, None, "50mm の線のはし", e, b - tick // 2, bt, tick, MARK)
        page.flatten().set_name("面付け")
        page.undo_enable()
    except Exception:
        page.delete()
        raise
    return page


def write_pdf(page, out_dir, name):
    out = export.check_out_dir(out_dir)
    path = export.reserve_output(out, export.output_name(name or "cards", "pdf"))
    try:
        gimp_io.strip_metadata(page)
        proc = Gimp.get_pdb().lookup_procedure("file-pdf-export-multi")
        cfg = proc.create_config()
        cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
        cfg.set_core_object_array("images", [page])
        cfg.set_property("uri", Gio.File.new_for_path(str(path)).get_uri())
        cfg.set_property("fill-background-color", True)
        if proc.run(cfg).index(0) != Gimp.PDBStatusType.SUCCESS:
            raise RuntimeError("PDF の書き出しに失敗しました")
    except Exception:
        export.release_output(path)
        raise
    return path


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "名刺・カードの面付け",
                                   ["sheet", "card-width", "card-height", "gap-x", "gap-y", "printer-margin",
                                    "place", "margin-left", "margin-top", "rotate", "safe-margin", "dpi",
                                    "output-folder", "pdf-name", "dry-run"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    preview, page, path, card = None, None, None, None
    notes = []
    try:
        dpi = int(g("dpi"))
        if dpi not in imposition.DPIS:
            raise ValueError("紙の上の解像度が正しくありません")
        manual = g("place") == "manual"
        plan = imposition.make_plan(g("sheet"), g("card-width"), g("card-height"), g("gap-x"), g("gap-y"),
                                    g("printer-margin"), g("margin-left") if manual else None,
                                    g("margin-top") if manual else None)
        iw, ih = image.get_width(), image.get_height()
        rot = g("rotate") and imposition.needs_rotation(iw, ih, *plan.card)
        cw, ch = (plan.card[1], plan.card[0]) if rot else plan.card       # 絵の向きでのカードの大きさ
        for name, box in text_boxes(image):
            d = imposition.outside_safe(box, iw, ih, cw, ch, g("safe-margin"))
            if d is not None:
                notes.append(f"文字「{name}」は、カードのふちから {d:.1f}mm です（内側の余白 {g('safe-margin'):g}mm より外）。"
                             "切る位置が少しずれると、欠けることがあります")
        if imposition.aspect_off(iw, ih, cw, ch) > imposition.ASPECT_TOL:
            notes.append(f"絵の縦横の比（{iw}x{ih}px）が、カード（{cw:g}×{ch:g}mm）と違います。"
                         "のばさずに収めたので、白い余白ができます")
        k = imposition.image_dpi(iw, ih, cw, ch)
        if k < imposition.MIN_IMAGE_DPI:
            notes.append(f"絵の細かさは、紙の上で約 {k:.0f}dpi です（{imposition.MIN_IMAGE_DPI}dpi より粗い。目安）。"
                         "文字がぼやけることがあります")
        bad = imposition.in_printer_margin(plan)
        if bad:
            notes.append(f"カード {'・'.join(map(str, bad))} が、プリンターの余白（{plan.printer_margin:g}mm）にかかります。"
                         "ふちが刷れないことがあります")
        card = gimp_io.visible_copy(image, "jpeg")          # 透明なところは白にする。メタデータなし
        if rot:
            card.rotate(Gimp.RotationType.DEGREES90)
        preview = make_page(card, plan, PREVIEW_DPI, preview=True)
        if not g("dry-run"):
            out_dir = gimp_io.gfile_to_path(g("output-folder"))
            if out_dir is None:
                raise ValueError("PDF を書き出すフォルダを選んでください")
            page = make_page(card, plan, dpi)
            path = write_pdf(page, out_dir, g("pdf-name"))
    except Exception as e:
        if preview is not None:
            preview.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        for x in (card, page):
            if x is not None:
                x.delete()
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(preview)
    lines = ["名刺・カードの面付け：" + imposition.describe(plan) + "。元の画像は変えていません"]
    if rot:
        lines.append("縦長の絵なので、90 度回して並べました（切ったあとは、元の向きで使えます）")
    lines += notes
    lines.append(f"書き出し：{path.name}（{dpi}dpi・メタデータなし）" if path else
                 "試し運転なので、並べ方の見本だけを作りました（PDF は作っていません）")
    lines += [imposition.NOTE_PRINT if imposition.scale_bar(plan) else imposition.NOTE_NO_BAR, imposition.NOTE_SHEET]
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, preview))
    rv.insert(2, GObject.Value(GObject.TYPE_INT, plan.count))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(4, GObject.Value(GObject.TYPE_STRING, path.name if path else ""))
    return rv


class CardSheet(Gimp.PlugIn):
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
        procedure.set_menu_label("名刺・カードの面付け（A4 に 10 面など）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("1 枚のカードの絵を、A4 などの紙に何枚も並べて、PDF にします",
                                    "最初は試し運転で、並べ方の見本だけを作ります。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        sheet = Gimp.Choice.new()
        for i, key in enumerate(imposition.SHEETS):
            label, w, h = paper.PAPERS[key]
            sheet.add(key, i, f"{label}（{w:g}x{h:g}mm）", "")
        procedure.add_choice_argument("sheet", "紙", None, sheet, "a4", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("card-width", "カードの幅（mm）", None, 20.0, 200.0, imposition.CARD_MM[0],
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("card-height", "カードの高さ（mm）", None, 20.0, 200.0, imposition.CARD_MM[1],
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("gap-x", "横のすき間（mm）", None, 0.0, 20.0, 0.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("gap-y", "縦のすき間（mm）", None, 0.0, 20.0, 0.0, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("printer-margin", "プリンターの余白（mm）", None, 0.0, 20.0, 5.0,
                                      GObject.ParamFlags.READWRITE)
        place = Gimp.Choice.new()
        place.add("center", 0, "紙の真ん中に寄せる", "")
        place.add("manual", 1, "左と上の余白を入れる（市販の台紙）", "")
        procedure.add_choice_argument("place", "置き方", None, place, "center", GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("margin-left", "左の余白（mm）", None, 0.0, 200.0, 14.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("margin-top", "上の余白（mm）", None, 0.0, 300.0, 11.0,
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("rotate", "縦長の絵は 90 度回して並べる", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_double_argument("safe-margin", "内側の余白（mm）", None, 0.0, 10.0, imposition.SAFE_MM,
                                      GObject.ParamFlags.READWRITE)
        dpi = Gimp.Choice.new()
        for i, v in enumerate(imposition.DPIS):
            dpi.add(str(v), i, f"{v}dpi", "")
        procedure.add_choice_argument("dpi", "紙の上の解像度", None, dpi, "300", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "PDF を書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("pdf-name", "PDF の名前", None, "cards", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（並べ方の見本だけ。PDF は作らない）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "並べ方の見本", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "面の数", None, 0, 1000, 0, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("pdf", "書き出した PDF の名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(CardSheet.__gtype__, sys.argv)
