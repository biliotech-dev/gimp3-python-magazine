#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-24：フレームに画像をはめる（Photoshop のフレームツールの代わり）

すること
- 選択範囲の形を枠にして、画像ファイルを新しいグループの中にはめる。枠の形は、グループのマスクにする
- 画像は「うめる」（すき間なし）か「おさめる」（全部見せる）で、縦横の比を変えずに大きさを合わせる
- 画像は GIMP 3.2 のリンクレイヤーで入れる（元のファイルを直すと、はめた画像も変わる）。コピーで入れることもできる

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない。ファイルは読むだけ（書かない）
- 元のレイヤーと選択範囲は変えない。読むのはふつうの画像ファイルだけ（リンク・フォルダ・大きすぎるファイルは断る）
- 画像の縦横は、GIMP が読みこむ前に、ファイルの見出しだけで確かめる（大きすぎる・分からないときは断る）
"""
import os
import stat
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import framefit, gimp_io, safety

PLUG_IN_PROC = "plug-in-gpm-frame"
PLUG_IN_BINARY = "gpm-frame"
FIELDS = ["file", "mode", "link"]
SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".gif", ".bmp"}


def check_file(gfile):
    if gfile is None or gfile.get_path() is None:
        raise ValueError("はめる画像のファイルを選んでください")
    path = Path(gfile.get_path())
    if path.suffix.lower() not in SUFFIXES:
        raise ValueError("はめられるのは PNG・JPEG・WebP・TIFF・GIF・BMP の画像だけです")
    try:
        st = os.lstat(path)
    except OSError:
        raise ValueError("はめる画像のファイルが見つかりません") from None
    if stat.S_ISLNK(st.st_mode):
        raise ValueError("リンクのファイルは使いません。元のファイルを選んでください")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("ふつうの画像ファイルを選んでください")
    if st.st_size > framefit.MAX_FILE_BYTES:
        raise ValueError(f"ファイルが大きすぎます（{st.st_size // (1024 * 1024)}MB。200MB まで）")
    return path


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フレームに画像をはめる", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        _ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(image)
        if not nonempty:
            raise ValueError("枠にする形を、選択範囲で作ってください")
        bw, bh = framefit.check_side("枠", x2 - x1, y2 - y1)
        gfile = g("file")
        path = check_file(gfile)
        framefit.check_source(path)                                  # GIMP が読みこむ前に、見出しだけで縦横を確かめる
        mode, link = g("mode"), g("link")
        name = safety.clean_text(path.stem, "?")[:40]
        image.undo_group_start()
        try:
            try:
                pic = Gimp.LinkLayer.new(image, gfile) if link else Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, image, gfile)
            except Exception:
                pic = None
            if pic is None:                                          # 見出しは正しくても、中身が壊れているとき
                raise ValueError("画像として読めませんでした（中身が画像か確かめてください）")
            src = (pic.get_width(), pic.get_height())
            w, h, dx, dy, scale = framefit.fit(src[0], src[1], bw, bh, mode)
            group = Gimp.GroupLayer.new(image, f"フレーム（{name}）")
            parent, pos = None, 0
            if len(drawables) == 1 and isinstance(drawables[0], Gimp.Layer):
                parent, pos = drawables[0].get_parent(), image.get_item_position(drawables[0])
            image.insert_layer(group, parent, pos)                   # 選んだレイヤーのすぐ上
            image.insert_layer(pic, group, 0)
            pic.set_name(name)
            pic.scale(w, h, False)
            pic.set_offsets(x1 + dx, y1 + dy)                        # 枠の真ん中に合わせる
            mask = group.create_mask(Gimp.AddMaskType.SELECTION)     # 枠の形は、画像ではなくグループのマスクに
            group.add_mask(mask)
        finally:
            image.undo_group_end()
        lines = [framefit.describe(name, mode, src, (w, h), (bw, bh)),
                 "リンクレイヤーで入れました（元のファイルを直すと、はめた画像も変わります）" if link
                 else "画像をコピーして入れました（元のファイルとは切りはなしています）"]
        note = framefit.upscale_note(scale)
        if note:
            lines.append(note)
        gx, gy = framefit.gap(w, h, bw, bh)
        if gx or gy:
            lines.append(f"枠の中に、すき間が横 {gx} 画素・縦 {gy} 画素あります（「おさめる」なので）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Frame(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("フレームに画像をはめる...")
        procedure.add_menu_path("<Image>/Layer/GPM")       # 新しいレイヤーを足すツールは「レイヤー」（DESIGN のメニューの決まり）
        procedure.set_documentation("選択範囲の形を枠にして、画像ファイルを新しいグループにはめます",
                                    "枠の形はグループのマスクにします。元のレイヤーと選択範囲は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("file", "はめる画像", None, Gimp.FileChooserAction.OPEN, False, None,
                                    GObject.ParamFlags.READWRITE)
        choice = Gimp.Choice.new()
        for i, k in enumerate(framefit.MODES):
            choice.add(k, i, framefit.LABELS[k], "")
        procedure.add_choice_argument("mode", "はめ方", None, choice, "cover", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("link", "リンクレイヤーで入れる（元のファイルを直すと変わる）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Frame.__gtype__, sys.argv)
