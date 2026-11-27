#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-52：引用カード（文を貼ると、改行・配色・文字の大きさを決めて画像にする）

すること
- 文（200 文字まで）と名前から、正方形・縦長・横長の新しい画像を作る
- 見えない文字と改行のゆれを取り、禁則つきで折り返す。最後の行が 1〜2 文字なら、幅を少しせまくして折り返し直す
- 枠に収まるいちばん大きい文字の大きさを探す。配色は 3 つの組み合わせか、コントラスト比 4.5 以上の 2 色
- 「作って書き出す」にすると、別の名前で PNG を書き出す（上書きしない）。メタデータは入れない

セキュリティと決まり
- 文のファイルは 4KB まで・UTF-8 だけ・リンクは断る。見えない向きを変える文字は断る（T05）
- 書き出しは予約した名前だけ（T05）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout, quotecard as Q, text
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-quotecard"
PLUG_IN_BINARY = "gpm-quotecard"
FONT = "Noto Sans CJK JP Regular"
FIELDS = ["quote", "quote-file", "name", "size", "theme", "bg-color", "text-color", "font", "output-folder",
          "file-name", "mode"]


def read_quote(quote, quote_file):
    p = gimp_io.gfile_to_path(quote_file)
    if p is None:
        return Q.clean(quote)
    if p.is_symlink() or not p.is_file():
        raise Q.QuoteError("文のファイルが見つかりません（リンクは使えません）")
    with open(p, "rb") as f:
        return Q.clean(Q.decode(f.read(Q.MAX_FILE + 1)))


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise Q.QuoteError(f"書体「{name}」が見つかりません")
    return font


def put(img, parent, s, font, size, color, x, y):
    t = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
    img.insert_layer(t, parent, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def draw(W, H, lines, size, name, font, bg, fg, accent):
    body, foot = Q.boxes(W, H)
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    gimp_io.add_rect_layer(img, None, "地", 0, 0, W, H, bg)
    group = Gimp.GroupLayer.new(img, "文")
    img.insert_layer(group, None, 0)
    step = round(size * Q.LINE_GAP)
    total = step * len(lines)
    _x, y0 = layout.center_offset(body.w, total, body.w, body.h)
    for i, s in enumerate(lines):
        put(img, group, s, font, size, fg, body.x, body.y + y0 + i * step + (step - size) // 2)
    bar_w = max(4, size // 10)
    gimp_io.add_rect_layer(img, None, "線", body.x - bar_w * 3, body.y + y0, bar_w, total, accent)
    if name:
        ns = max(Q.MIN_SIZE, round(size * 0.6))
        label = f"― {name}"
        w = Gimp.text_get_extents_font(label, float(ns), font)[1]
        put(img, None, label, font, ns, fg, foot.x + foot.w - w, foot.y + (foot.h - ns) // 2)
    img.undo_enable()
    return img


def make(quote, quote_file, name, size_key, theme, bg, fg, font_name, out_dir, file_name, mode):
    if mode not in Q.MODES:
        raise Q.QuoteError("することの選び方がちがいます")
    W, H = Q.size_of(size_key)
    s = read_quote(quote, quote_file)
    name = Q.check_name(name)
    bg, fg, accent, ratio = Q.colors(theme, bg, fg)
    file_name = text.check_user_text("保存する名前", file_name, 60)
    font = get_font(font_name)
    body, _foot = Q.boxes(W, H)
    got = Q.fit(s, body, lambda t, z: Gimp.text_get_extents_font(t, float(z), font)[1])
    size, lines, kept = got if got else (None, [], False)
    out = Q.plan(W, H, size, lines, ratio, kept)
    if mode == "preview":
        return None, None, out
    if out_dir is None:
        raise Q.QuoteError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    img = draw(W, H, lines, size, name, font, bg, fg, accent)
    target = export.reserve_output(dst, f"{file_name}.png")
    flat = img.duplicate()
    try:
        flat.flatten()
        gimp_io.export_image(flat, target, "png")
    except Exception:
        export.release_output(target)
        img.delete()
        raise
    finally:
        flat.delete()
    return img, target, out + [f"→ {target.name}"]


def run(procedure, config, data):
    interactive = config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE
    if interactive and not gimp_io.show_dialog(procedure, config, "引用カード", FIELDS, PLUG_IN_BINARY):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        img, target, out = make(g("quote"), g("quote-file"), g("name"), g("size"), g("theme"), g("bg-color"),
                                g("text-color"), g("font"), gimp_io.gfile_to_path(g("output-folder")),
                                g("file-name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    if img is not None:
        if interactive:
            Gimp.Display.new(img)
        else:
            img.delete()
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, target.name if target else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class QuoteCard(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("引用カードを作る...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しい画像を作るので「ファイル」
        procedure.set_documentation("文を貼ると、禁則つきの改行・配色・文字の大きさを決めて、引用カードの画像を作ります",
                                    "最初は見るだけです。書き出すときは別の名前で保存し、上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_string_argument("quote", f"文（{Q.MAX_CHARS} 文字まで）", None, "", rw)
        procedure.add_file_argument("quote-file", "文のファイル（UTF-8・改行を入れたいとき。選べば上の文より先）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_string_argument("name", f"名前（空でもよい・{Q.MAX_NAME} 文字まで）", None, "", rw)
        size = Gimp.Choice.new()
        for i, (k, v) in enumerate(Q.SIZES.items()):
            size.add(k, i, v[0], "")
        procedure.add_choice_argument("size", "大きさ", None, size, "square", rw)
        theme = Gimp.Choice.new()
        for i, (k, v) in enumerate(Q.THEMES.items()):
            theme.add(k, i, v[0], "")
        procedure.add_choice_argument("theme", "配色", None, theme, "paper", rw)
        procedure.add_string_argument("bg-color", "地の色（自分で決めるとき・#RRGGBB）", None, "#FFFFFF", rw)
        procedure.add_string_argument("text-color", "字の色（自分で決めるとき・#RRGGBB）", None, "#222222", rw)
        procedure.add_string_argument("font", "書体の名前", None, FONT, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("file-name", "保存する名前（.png がつく）", None, "引用カード", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(Q.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出したファイルの名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(QuoteCard.__gtype__, sys.argv)
