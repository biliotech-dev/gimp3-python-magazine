#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-58：ブログの記事の一覧から、OGP 画像（1200×630）をまとめて作る

すること
- 記事の一覧の CSV（1 行目に title と slug）か、Markdown のフォルダ（頭の「---」の中の title・slug）を読む
- 記事ごとに、タイトルを禁則つきで折り返し、枠に収まるいちばん大きい文字にして、1200×630 の PNG を作る
- 名前は「slug.png」。最初は「見るだけ」。「作って書き出す」にすると、保存先のフォルダの直下に書く（上書きしない）

セキュリティと決まり
- CSV と Markdown は、ただの文字として読む。YAML の load・eval は使わない。1 ファイルの大きさと件数に上限（T03）
- slug は英小文字・数字・「-」だけ。「../」や「/」のある slug の記事は飛ばす。保存先の直下にだけ書く（T04）
- 同じ名前があれば別の名前にする。元の一覧は変えない（T05）
- PNG には Exif・XMP・文字の情報を入れない。ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import os
import stat
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, layout, ogp as O, text
from gpm_core.safety import chosen_base

PROC = "plug-in-gpm-ogp"
PLUG_IN_BINARY = "gpm-ogp"
FIELDS = ["list-file", "md-folder", "site-name", "bg-color", "text-color", "accent-color", "font", "output-folder", "mode"]
FONT = "Noto Sans CJK JP Bold"
FILE_MAX = 8 * 1024 * 1024              # Facebook の説明の上限（8MB）


def read_limited(path, max_bytes):
    """リンクをたどらずに開き、ふつうのファイルだけを、上限まで読む。"""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise O.OgpError(f"{os.path.basename(path)} はふつうのファイルではありません")
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:
        raise O.OgpError(f"{os.path.basename(path)} が大きすぎます（{max_bytes // 1024}KB まで）")
    return data


def read_posts(list_file, md_folder):
    if (list_file is None) == (md_folder is None):
        raise O.OgpError("CSV か Markdown のフォルダの、どちらか 1 つを選んでください")
    if list_file is not None:
        posts, skipped = O.read_csv(read_limited(list_file, O.MAX_CSV_BYTES))
    else:
        base = chosen_base(md_folder)
        files, unread = [], []
        with os.scandir(base) as it:
            for e in sorted(it, key=lambda e: e.name):
                if e.name.startswith(".") or not e.name.endswith(".md") or e.is_symlink() or not e.is_file():
                    continue
                if len(files) >= O.MAX_POSTS:
                    raise O.OgpError(f"記事は {O.MAX_POSTS} 件までです")
                try:
                    files.append((e.name, read_limited(e.path, O.MAX_MD_BYTES)))
                except (OSError, ValueError) as err:
                    unread.append((e.name, gimp_io.short_error(err)))
        posts, skipped = O.read_folder(files)
        skipped = unread + skipped
    posts, dup = O.dedupe(posts)
    return posts, skipped + dup


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise O.OgpError(f"書体「{name}」が見つかりません")
    return font


def put(img, s, font, size, color, x, y):
    t = Gimp.TextLayer.new(img, s, font, size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def draw(lines, size, site, font, bg, fg, accent):
    bx, by, bw, bh = O.TITLE_BOX
    img = Gimp.Image.new(O.W, O.H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    gimp_io.add_rect_layer(img, None, "地", 0, 0, O.W, O.H, bg)
    gimp_io.add_rect_layer(img, None, "帯", 0, 0, O.W, 12, accent)
    step = round(size * O.LINE_GAP)
    _x, y0 = layout.center_offset(bw, step * len(lines), bw, bh)
    texts = [put(img, s, font, size, fg, bx, by + y0 + i * step + (step - size) // 2) for i, s in enumerate(lines)]
    if site:
        texts.append(put(img, site, font, 32, accent, O.SITE_BOX[0], O.SITE_BOX[1]))
    for t in texts:                                      # 本当の大きさで、はみ出していないか確かめる
        x, y = t.get_offsets()[1:]
        if x + t.get_width() > O.W - O.MARGIN or y + t.get_height() > O.H:
            img.delete()
            raise O.OgpError(f"文字が枠からはみ出しました：{t.get_text()[:20]}")
    img.flatten()
    return img


def make(list_file, md_folder, site, bg, fg, accent, font_name, out_dir, mode):
    if mode not in O.MODES:
        raise O.OgpError("することの選び方がちがいます")
    site = text.check_user_text("サイトの名前", site, 40, allow_empty=True)
    bg, fg, accent = (text.check_color(c) for c in (bg, fg, accent))
    font = get_font(font_name)
    posts, skipped = read_posts(list_file, md_folder)
    if not posts:
        raise O.OgpError("画像にできる記事がありません" + (f"（{skipped[0][0]}：{skipped[0][1]}）" if skipped else ""))
    plans = []
    for p in posts:
        try:
            size, lines = O.fit_title(p.title, lambda t, z: Gimp.text_get_extents_font(t, float(z), font)[1])
            plans.append((p, size, lines))
        except O.OgpError as e:
            skipped.append((p.where, str(e)))
    if not plans:
        raise O.OgpError(f"画像にできる記事がありません（{skipped[0][0]}：{skipped[0][1]}）")
    out = [f"記事 {len(plans)} 件・{O.W}×{O.H}px・飛ばした {len(skipped)} 件"]
    out += [f"飛ばした：{w}（{why}）" for w, why in skipped]
    out += [O.describe(p, size, lines) for p, size, lines in plans]
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise O.OgpError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    written = []
    for p, size, lines in plans:
        img = draw(lines, size, site, font, bg, fg, accent)
        target = export.reserve_output(dst, O.file_name(p.slug))
        try:
            gimp_io.export_image(img, target, "png")
            if target.stat().st_size > FILE_MAX:
                raise O.OgpError(f"{target.name} が 8MB をこえました")
        except Exception:
            export.release_output(target)
            raise
        finally:
            img.delete()
        written.append(target)
    return written, out + [f"→ {t.name}" for t in written]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "OGP 画像", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        written, out = make(gimp_io.gfile_to_path(g("list-file")), gimp_io.gfile_to_path(g("md-folder")),
                            g("site-name"), g("bg-color"), g("text-color"), g("accent-color"), g("font"),
                            gimp_io.gfile_to_path(g("output-folder")), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_INT, len(written)))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Ogp(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("OGP 画像（記事の一覧から）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("記事の一覧（CSV か Markdown）から、1200×630 の OGP 画像をまとめて作ります",
                                    "最初は見るだけです。書き出すときは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("list-file", "記事の一覧の CSV（title・slug）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, rw)
        procedure.add_file_argument("md-folder", "または、Markdown のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("site-name", "サイトの名前（下に出す）", None, "", rw)
        procedure.add_string_argument("bg-color", "地の色（#RRGGBB）", None, "#1F3A5F", rw)
        procedure.add_string_argument("text-color", "文字の色（#RRGGBB）", None, "#FFFFFF", rw)
        procedure.add_string_argument("accent-color", "帯とサイトの名前の色（#RRGGBB）", None, "#F2B134", rw)
        procedure.add_string_argument("font", "書体", None, FONT, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(O.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_int_return_value("count", "書き出した枚数", None, 0, O.MAX_POSTS, 0, rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Ogp.__gtype__, sys.argv)
