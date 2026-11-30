#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-56：写真のフォルダから Web ギャラリーを作る

すること
- 入力のフォルダの写真を 1 枚ずつ開き、向きを直し、大きい写真と一覧用の小さい写真の JPEG にする
- 写真の名前は photo-01.jpg・thumb-01.jpg のように番号にする（元の名前は出さない）
- 一覧のページ（index.html）と見た目の CSS（style.css）を作る
- 「作って書き出す」にすると、保存先のフォルダの直下に、新しいフォルダ（gallery、gallery (2)…）を作って、その中にだけ書く

セキュリティと決まり
- 元の写真は変えない。入力と保存先は別のフォルダ（T05）
- JPEG には Exif（位置情報・カメラ・日時）・XMP・IPTC・サムネイル・コメントを入れない。GIMP の環境設定が
  「書き出す」（最初の設定）でも、書き出しの呼び出しのたびに 5 つとも切る（T09）
- ページの文字はすべて escape する。外のスクリプト・フォント・解析のタグは入れず、CSP の meta をつける。書く前に危ないタグを調べる
- 外のライブラリを入れない（T02）。AI は使わない（T10 は当てはまらない）。ネットにつながない。公開（アップロード）はしない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gallery as G, gimp_io, text
from gpm_core.imageinfo import read_image_info
from gpm_core.safety import check_image_size

PROC = "plug-in-gpm-gallery"
PLUG_IN_BINARY = "gpm-gallery"
FIELDS = ["input-folder", "output-folder", "title", "long-side", "thumb-side", "captions", "quality", "mode"]


def survey(files):
    """先頭だけ読んで、大きさを確かめる。開けないものは飛ばす。"""
    ok, skipped = [], []
    for src in files:
        try:
            info = read_image_info(src)
            check_image_size(info.width, info.height)
            ok.append((src, info))
        except Exception as e:
            skipped.append((src.name, gimp_io.short_error(e)))
    return ok, skipped


def save_pair(src, info, folder, photo, thumb, long_side, thumb_side, quality):
    img, _ = gimp_io.open_checked(src)
    try:
        if info.format == "gif" and len(img.get_layers()) > 1:
            raise ValueError("アニメーション GIF は対象外です")
        gimp_io.apply_orientation(img)            # 向きの情報どおりに回してから、メタデータを消す
        gimp_io.to_rgb(img)
        gimp_io.flatten_onto(img, "#FFFFFF")
        gimp_io.strip_metadata(img)
        (pw, ph), (tw, th) = G.sizes(img.get_width(), img.get_height(), long_side, thumb_side)
        gimp_io.scale_to(img, pw, ph)
        gimp_io.export_jpeg_clean(img, folder / "photos" / photo, quality)    # 環境設定にかかわらず 5 つとも切る
        gimp_io.scale_to(img, tw, th)
        gimp_io.export_jpeg_clean(img, folder / "thumbs" / thumb, quality)
        return tw, th
    finally:
        img.delete()


def pref_line():
    p = gimp_io.export_prefs()
    on = [gimp_io.PREF_NAMES[k] for k, v in p.items() if v]
    head = f"環境設定で書き出す設定のもの：{'・'.join(on)}" if on else "環境設定で書き出す設定のもの：なし"
    return head + "（このツールは、5 つとも入れずに書き出しました）"


def make(src_dir, dst_dir, title, long_side, thumb_side, kind, quality, mode):
    if mode not in G.MODES:
        raise G.GalleryError("することの選び方がちがいます")
    title = text.check_user_text("ページの題", title, G.MAX_TITLE)
    G.check_range("大きい写真の長い辺", long_side, G.LONG)
    G.check_range("小さい写真の長い辺", thumb_side, G.THUMB)
    G.check_range("JPEG の品質", quality, G.QUALITY)
    G.sizes(thumb_side, thumb_side, long_side, thumb_side)        # 小さい写真のほうが大きければ、ここで断る
    G.caption("a", 1, kind)
    src_dir, dst_dir = export.check_folders(src_dir, dst_dir)
    files, skipped = export.list_images(src_dir)
    usable, bad = survey(files)
    skipped = bad + skipped
    if not usable:
        raise G.GalleryError("ギャラリーにできる写真がありません")
    if mode == "preview":
        out = G.describe(len(usable), skipped, long_side, thumb_side, kind)
        return None, out + [f"{i:02d}：{s.name}（{f.width}×{f.height}）" for i, (s, f) in enumerate(usable, 1)]
    folder = G.reserve_dir(dst_dir, "gallery")
    (folder / "photos").mkdir()
    (folder / "thumbs").mkdir()
    items, total = [], len(usable)
    for i, (src, info) in enumerate(usable, 1):
        gimp_io.progress(i - 1, total, f"ギャラリー {i}/{total}")
        photo, thumb = G.names(len(items) + 1, total)
        try:
            tw, th = save_pair(src, info, folder, photo, thumb, long_side, thumb_side, quality)
        except Exception as e:                     # 1 枚の失敗で全体を止めない
            skipped.append((src.name, gimp_io.short_error(e)))
            for p in (folder / "photos" / photo, folder / "thumbs" / thumb):
                p.unlink(missing_ok=True)
            continue
        items.append(G.Item(photo, thumb, tw, th, G.caption(src.name, len(items) + 1, kind)))
    if not items:                                  # 作ったのは空のフォルダだけなので、消して断る
        for d in (folder / "photos", folder / "thumbs", folder):
            d.rmdir()
        raise G.GalleryError("ギャラリーにできる写真がありません：" + "・".join(r for _, r in skipped[:3]))
    doc = G.page(title, items)
    found = G.risky(doc)
    if found:                                      # escape していれば、ここには来ない
        raise G.GalleryError("ページに危ないタグがあったので、書き出しを止めました：" + "・".join(found))
    G.write_new(folder / "style.css", G.CSS)
    G.write_new(folder / "index.html", doc)
    out = G.describe(len(items), skipped, long_side, thumb_side, kind) + [pref_line()]
    return folder, out + [f"→ {folder.name}/index.html"]


def run(procedure, config, data):
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "Web ギャラリー", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        folder, out = make(gimp_io.gfile_to_path(g("input-folder")), gimp_io.gfile_to_path(g("output-folder")),
                           g("title"), g("long-side"), g("thumb-side"), g("captions"), g("quality"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, folder.name if folder else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Gallery(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("Web ギャラリー（写真の一覧のページ）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("フォルダの写真を縮めて、一覧のページ（HTML）を作ります",
                                    "元の写真は変えません。メタデータは書き出しません。公開はしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode, Gimp.RunMode.NONINTERACTIVE, rw)
        procedure.add_file_argument("input-folder", "写真のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（写真とは別）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("title", "ページの題", None, "作品集", rw)
        procedure.add_int_argument("long-side", "大きい写真の長い辺（px）", None, G.LONG[0], G.LONG[1], G.LONG[2], rw)
        procedure.add_int_argument("thumb-side", "一覧の小さい写真の長い辺（px）", None,
                                   G.THUMB[0], G.THUMB[1], G.THUMB[2], rw)
        cap = Gimp.Choice.new()
        for i, (k, label) in enumerate(G.CAPTIONS.items()):
            cap.add(k, i, label, "")
        procedure.add_choice_argument("captions", "写真の下の文", None, cap, "number", rw)
        procedure.add_int_argument("quality", "JPEG の品質", None, G.QUALITY[0], G.QUALITY[1], G.QUALITY[2], rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(G.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("folder", "作ったフォルダの名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Gallery.__gtype__, sys.argv)
