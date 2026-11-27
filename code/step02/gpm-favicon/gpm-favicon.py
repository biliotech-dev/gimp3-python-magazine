#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-17：ファビコンとアプリのアイコン一式

すること
- 開いている画像（見えている状態）を正方形にして、次のファイルを新しいフォルダ「favicon」に書き出す
  favicon.ico（16・32px など）、apple-touch-icon.png（180px）、icon-192.png、icon-512.png、
  icon-maskable-512.png（丸く切り抜かれてもよい形）、manifest.webmanifest、favicon-tags.html（HTML のタグ）
- 16px のときタブの上で見えるか、マスカブルの安全な円からはみ出していないかを知らせる
- 見本の画像（タブに置いた 16px・切り抜いたときの形）を新しく作る

セキュリティと決まり
- 元の画像は変えない（T05）
- 書き出しは、選んだフォルダの中に新しく作る「favicon」（あれば「favicon (2)」）の中だけ。上書きしない（T04・T05）
- 途中で失敗したら、そのとき作ったファイルとフォルダだけを消す
- manifest は json、HTML は html.escape で作る。置き場所に使える文字を決めて、ほかのサイトや javascript: は断る
- ロゴは、自分のものか使ってよいものだけ（T16。記事で説明）
- 書き出す画像には、メタデータを入れない（T09）
- ネットにつながない。外部コマンドを呼ばない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, Gegl, Gio, GLib, GObject

from gpm_core import export, favicon, gimp_io

PLUG_IN_PROC = "plug-in-gpm-favicon"
PLUG_IN_BINARY = "gpm-favicon"
SHEET_BG = "#E6E6E6"
LIGHT_TAB, DARK_TAB = "#FFFFFF", "#202020"     # 見本のタブの色（tab_contrast の 255・32 に合わせる）
RING = "#E01E1E"


def square_copy(image, sq):
    """見えている状態を、透明を残したまま正方形にしたコピー。"""
    dup = gimp_io.visible_copy(image, "png")
    try:
        layer = dup.get_layers()[0]
        if not layer.has_alpha():
            layer.add_alpha()
        if sq.fit == "crop":
            dup.crop(sq.side, sq.side, sq.x, sq.y)
        else:
            dup.resize(sq.side, sq.side, sq.x, sq.y)
            layer.resize_to_image_size()
    except Exception:
        dup.delete()
        raise
    return dup


def sized(src, size, bg=None):
    """src を size x size にしたコピー。bg があれば、その色の上に1枚にする（透明をなくす）。"""
    c = src.duplicate()
    gimp_io.scale_to(c, size, size)
    if bg:
        gimp_io.flatten_onto(c, bg)
    return c


def maskable_image(src, mode, bg):
    inner = favicon.safe_px(512, mode)
    img = Gimp.Image.new(512, 512, Gimp.ImageBaseType.RGB)
    try:
        layer = Gimp.Layer.new_from_drawable(src.get_layers()[0], img)
        img.insert_layer(layer, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.LOHALO)
            layer.scale(inner, inner, False)
        finally:
            Gimp.context_pop()
        layer.set_offsets((512 - inner) // 2, (512 - inner) // 2)
        layer.resize_to_image_size()
        gimp_io.flatten_onto(img, bg)
    except Exception:
        img.delete()
        raise
    return img


def pixels(img, fmt="R'G'B'A u8"):
    layer = img.get_layers()[0]
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, fmt, Gegl.AbyssPolicy.NONE))


def paste(sheet, src, x, y, size=None, nearest=False, name="絵"):
    layer = Gimp.Layer.new_from_drawable(src.get_layers()[0], sheet)
    layer.set_name(name)
    sheet.insert_layer(layer, None, 0)
    if size and size != layer.get_width():
        Gimp.context_push()
        try:
            Gimp.context_set_interpolation(Gimp.InterpolationType.NONE if nearest else Gimp.InterpolationType.LOHALO)
            layer.scale(size, size, False)
        finally:
            Gimp.context_pop()
    layer.set_offsets(x, y)
    return layer


def circle_cut(sheet, layer, x, y, d):
    """layer の、直径 d の円の外を透明にする（丸く切り抜かれたときの見本）。"""
    if not layer.has_alpha():
        layer.add_alpha()
    sheet.select_ellipse(Gimp.ChannelOps.REPLACE, x, y, d, d)
    Gimp.Selection.invert(sheet)
    layer.edit_clear()
    Gimp.Selection.none(sheet)


def ring(sheet, cx, cy, r, width=2):
    layer = Gimp.Layer.new(sheet, "安全な円（半径 40%）", sheet.get_width(), sheet.get_height(),
                           Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    sheet.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    sheet.select_ellipse(Gimp.ChannelOps.REPLACE, cx - r, cy - r, 2 * r, 2 * r)
    sheet.select_ellipse(Gimp.ChannelOps.SUBTRACT, cx - r + width, cy - r + width, 2 * (r - width), 2 * (r - width))
    Gimp.context_push()
    try:
        Gimp.context_set_foreground(Gegl.Color.new(RING))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    finally:
        Gimp.context_pop()
    Gimp.Selection.none(sheet)


def sheet_image(i16, i32, apple, mask):
    """見本：上はタブ（明るい・暗い）に置いた 16px と、4 倍に拡大した 16px・32px。
    下は 180px、丸く切り抜いたマスカブル、安全な円を描いたマスカブル。"""
    W, H = 760, 460
    sheet = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        sheet.undo_disable()
        gimp_io.add_rect_layer(sheet, None, "台紙", 0, 0, W, H, SHEET_BG)
        for k, color in enumerate((LIGHT_TAB, DARK_TAB)):
            y = 20 + k * 100
            gimp_io.add_rect_layer(sheet, None, "タブ", 20, y, 720, 80, color)
            paste(sheet, i16, 40, y + 32, name="16px（そのまま）")
            paste(sheet, i16, 80, y + 8, 64, nearest=True, name="16px（4 倍）")
            paste(sheet, i32, 170, y + 8, 64, nearest=True, name="32px（2 倍）")
        paste(sheet, apple, 20, 240, name="180px")
        cut = paste(sheet, mask, 220, 240, 180, name="マスカブル（丸く切り抜いた形）")
        circle_cut(sheet, cut, 220, 240, 180)
        paste(sheet, mask, 420, 240, 180, name="マスカブル（そのまま）")
        ring(sheet, 510, 330, 72)                     # 180px の 40% = 72px
        sheet.undo_enable()
    except Exception:
        sheet.delete()
        raise
    return sheet


def ico_image(src, sizes):
    img = Gimp.Image.new(max(sizes), max(sizes), Gimp.ImageBaseType.RGB)
    for s in sorted(sizes, reverse=True):
        one = sized(src, s)
        try:
            layer = Gimp.Layer.new_from_drawable(one.get_layers()[0], img)
            layer.set_name(f"{s}x{s}")
            img.insert_layer(layer, None, 0)
        finally:
            one.delete()
    return img


def export_ico(img, path):
    proc = Gimp.get_pdb().lookup_procedure("file-ico-export")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    if proc.run(cfg).index(0) != Gimp.PDBStatusType.SUCCESS:
        raise RuntimeError("favicon.ico を書き出せませんでした")


def new_folder(out_dir):
    """選んだフォルダの中に「favicon」を新しく作る。あれば「favicon (2)」…（既にあるフォルダは使わない）。"""
    base = export.check_out_dir(out_dir)
    for name in favicon.folder_candidates():
        target = base / name
        try:
            target.mkdir()
            return target
        except FileExistsError:
            continue
    raise FileExistsError("フォルダの名前を決められませんでした")


def write_all(folder, made, imgs, ico_sizes, texts):
    """made に、書いたファイルを順に足していく（失敗したとき、これだけを消す）。"""
    def reserve(name):
        p = folder / name
        open(p, "xb").close()                       # 新しいフォルダの中でも、念のため上書きしない
        made.append(p)
        return p
    export_ico(imgs["ico"], reserve(favicon.ICO))
    got = favicon.ico_sizes((folder / favicon.ICO).read_bytes())
    if sorted(got) != [(s, s) for s in sorted(ico_sizes)]:      # 並び順は画像によって変わるので、並べ替えて比べる
        raise RuntimeError(f"favicon.ico の中身が違います：{got}")
    for name, img in imgs["png"]:
        one = img.duplicate()
        try:
            gimp_io.strip_metadata(one)
            gimp_io.export_image(one, reserve(name), "png")
        finally:
            one.delete()
    for name, text in texts:
        p = reserve(name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


def remove_made(folder, made):
    for p in reversed(made):
        try:
            p.unlink()
        except OSError:
            pass
    try:
        folder.rmdir()                              # 空のときだけ消える
    except OSError:
        pass


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ファビコン・アプリアイコン一式",
                                   ["fit", "ico", "maskable", "background", "theme", "name", "short-name",
                                    "prefix", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    opened = []
    try:
        sq = favicon.square_plan(image.get_width(), image.get_height(), g("fit"))
        sizes = favicon.check_ico(g("ico"))
        mode = None if g("maskable") == "none" else g("maskable")
        bg = favicon.check_color(g("background"), "背景の色")
        theme = favicon.check_color(g("theme"), "テーマの色")
        name = favicon.check_text(g("name"), "アプリの名前", favicon.MAX_NAME)
        short = favicon.check_text(g("short-name") or name, "短い名前", favicon.MAX_SHORT)
        prefix = favicon.check_prefix(g("prefix"))
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        if out_dir is None:
            raise ValueError("書き出すフォルダを選んでください")
        export.check_out_dir(out_dir)
        src = square_copy(image, sq)
        opened.append(src)
        i16, i32 = sized(src, 16), sized(src, 32)
        apple = sized(src, favicon.APPLE[1], bg)
        opened += [i16, i32, apple]
        icons = []
        for n, s in favicon.ICONS:
            icons.append((n, sized(src, s)))
            opened.append(icons[-1][1])
        outside = 0
        if mode:
            mask = maskable_image(src, mode, bg)
            opened.append(mask)
            rgb = tuple(int(bg[k:k + 2], 16) for k in (1, 3, 5))
            outside = favicon.outside_safe(pixels(mask), 512, rgb)
            icons.append((favicon.MASKABLE[0], mask))
        else:
            mask = sized(src, 512, bg)
            opened.append(mask)
        found = favicon.notes(sq, image.get_width(), image.get_height(), outside, mode or "circle")
        found += favicon.faint_notes(favicon.tab_contrast(pixels(i16)))
        ico = ico_image(src, sizes)
        opened.append(ico)
        texts = [(favicon.MANIFEST, favicon.manifest(name, short, theme, bg, prefix, bool(mode))),
                 (favicon.TAGS, favicon.tags(prefix, theme, sizes))]
        sheet = sheet_image(i16, i32, apple, mask)
    except Exception as ex:
        for img in opened:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    folder, made = None, []
    try:
        folder = new_folder(out_dir)
        write_all(folder, made, {"ico": ico, "png": [(favicon.APPLE[0], apple)] + icons}, sizes, texts)
    except Exception as ex:
        if folder is not None:
            remove_made(folder, made)
        sheet.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(ex)))
    finally:
        for img in opened:
            img.delete()
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(sheet)
    saved = [folder.name] + [p.name for p in made]
    lines = [favicon.describe(sq, sizes, mode) + "。元の画像は変えていません",
             f"書き出し（メタデータなし）：{folder.name}/ に {len(made)} 個"] + found
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, sheet))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(3, GObject.Value(GObject.TYPE_STRV, found))
    rv.insert(4, GObject.Value(GObject.TYPE_STRV, saved))
    return rv


class Favicon(Gimp.PlugIn):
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
        procedure.set_menu_label("ファビコン・アプリアイコン一式...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("ファビコンとアプリのアイコン一式、manifest と HTML のタグを書き出します",
                                    "選んだフォルダの中に新しいフォルダを作って書き出します。元の画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        fit = Gimp.Choice.new()
        fit.add("crop", 0, "はみ出しを切る（切り抜き）", "")
        fit.add("pad", 1, "透明の余白を足す", "")
        procedure.add_choice_argument("fit", "正方形にするしかた", None, fit, "crop", GObject.ParamFlags.READWRITE)
        ico = Gimp.Choice.new()
        for i, key in enumerate(favicon.ICO_CHOICES):
            ico.add(key, i, "・".join(str(s) for s in favicon.ICO_CHOICES[key]) + "px", "")
        procedure.add_choice_argument("ico", "favicon.ico に入れる大きさ", None, ico, "16-32",
                                      GObject.ParamFlags.READWRITE)
        mask = Gimp.Choice.new()
        mask.add("circle", 0, "作る（丸いロゴ：直径 80% に収める）", "")
        mask.add("square", 1, "作る（四角いロゴ：角まで円に収める）", "")
        mask.add("none", 2, "作らない", "")
        procedure.add_choice_argument("maskable", "マスカブルのアイコン", None, mask, "circle",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("background", "背景の色（180px・マスカブル。#RRGGBB）", None, "#FFFFFF",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("theme", "テーマの色（#RRGGBB）", None, "#FFFFFF", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("name", "アプリの名前", None, "My Site", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("short-name", "短い名前（空なら名前と同じ）", None, "",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("prefix", "置き場所（例：/ や /assets/）", None, "/",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ（この中に favicon を作る）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("preview", "見本の画像", None, False, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("notes", "知らせ", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("saved", "作ったフォルダとファイルの名前", None,
                                                GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Favicon.__gtype__, sys.argv)
