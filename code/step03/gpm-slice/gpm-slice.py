#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-26：ガイドで切って HTML に書き出す（Photoshop のスライスと「Web 用に保存」の代わり）

すること
- 画像のガイドの位置で、見えている絵を切り分け、1 枚ずつ画像ファイルにする
- 切った画像を、元の並びのまま並べる index.html を作る（表ではなく CSS のグリッド）
- 書き出す先は、選んだフォルダの中に新しく作る「名前-web」フォルダ（同じ名前があれば「名前-web (2)」）

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 開いている画像は変えない（複製から切る）。メタデータは書き出さない。既にあるフォルダ・ファイルには書かない
- HTML の文字は全部エスケープし、スクリプトは入れない
"""
import os
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, safety, slicehtml

PLUG_IN_PROC = "plug-in-gpm-slice"
PLUG_IN_BINARY = "gpm-slice"
FIELDS = ["output-folder", "format", "quality", "title"]


def guides(image):
    """(縦のガイドの x の一覧, 横のガイドの y の一覧)。"""
    xs, ys, g = [], [], image.find_next_guide(0)
    while g:
        pos = image.get_guide_position(g)
        (ys if image.get_guide_orientation(g) == Gimp.OrientationType.HORIZONTAL else xs).append(pos)
        g = image.find_next_guide(g)
    return xs, ys


def new_folder(out_dir: Path, stem: str) -> Path:
    """選んだフォルダの中に、まだない名前で「名前-web」を作る。
    同じ名前があれば、フォルダでもファイルでもリンクでも使わず（リンクはたどらない）、「(2)」「(3)」と次の名前にする。"""
    name = f"{stem}-web"
    for i in range(1, 100):
        cand = out_dir / (name if i == 1 else f"{name} ({i})")
        if cand.parent != out_dir or os.path.lexists(cand):
            continue
        try:
            os.mkdir(cand)
            return cand
        except FileExistsError:
            continue
    raise FileExistsError(f"書き出すフォルダの名前を決められませんでした（「{name}」から「{name} (99)」まで、全部あります）")


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "ガイドで切って HTML に書き出す", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        fmt = g("format")
        w, h = image.get_width(), image.get_height()
        gimp_io.check_image_size(w, h)
        gx, gy = guides(image)
        if not gx and not gy:
            raise ValueError("ガイドがありません。切りたい場所に、先にガイドを引いてください")
        xs, ys = slicehtml.edges(gx, w), slicehtml.edges(gy, h)
        ps = slicehtml.pieces(xs, ys)
        f = image.get_file()
        name = Path(f.get_path()).stem if f is not None and f.get_path() else image.get_name().rsplit(".", 1)[0]
        stem = safety.safe_filename(name, default="slice")[:60]
        title = safety.clean_text(g("title").strip() or name, "?")
        names = [slicehtml.piece_name(stem, p, len(ys) - 1, len(xs) - 1, export.FORMAT_EXT[fmt]) for p in ps]
        folder = new_folder(out_dir, stem)
        imgdir = folder / slicehtml.IMAGE_DIR
        os.mkdir(imgdir)
        work = image.duplicate()                                     # 開いている画像には触れない
        try:
            gimp_io.to_rgb(work)
            work.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
            if fmt == "jpeg":
                gimp_io.flatten_onto(work, "#FFFFFF")
            gimp_io.strip_metadata(work)
            for i, (p, n) in enumerate(zip(ps, names)):
                gimp_io.progress(i, len(ps), f"書き出し {i + 1}/{len(ps)}")
                one = work.duplicate()
                try:
                    one.crop(p.w, p.h, p.x, p.y)
                    out = export.reserve_output(imgdir, n)
                    try:
                        gimp_io.export_image(one, out, fmt, g("quality"))
                    except Exception:
                        export.release_output(out)
                        raise
                finally:
                    one.delete()
        finally:
            work.delete()
        with open(folder / "index.html", "x", encoding="utf-8") as fh:
            fh.write(slicehtml.page(title, xs, ys, names, ps))
        lines = [f"{slicehtml.describe(xs, ys)}（フォルダ：{folder.name}）",
                 f"index.html（幅 {w}×高さ {h}）と、{slicehtml.IMAGE_DIR} の中に {len(ps)} 枚：{names[0]} 〜 {names[-1]}"]
        dup = (slicehtml.dropped(gx, w)[0] + slicehtml.dropped(gy, h)[0],
               slicehtml.dropped(gx, w)[1] + slicehtml.dropped(gy, h)[1])
        if any(dup):
            lines.append(f"重なったガイド {dup[0]} 本と、画像の端か外のガイド {dup[1]} 本は使っていません")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Slice(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("ガイドで切って HTML に書き出す...")
        procedure.add_menu_path("<Image>/File/GPM")        # ファイルを書くツールは「ファイル」（DESIGN のメニューの決まり）
        procedure.set_documentation("ガイドの位置で画像を切り、切った画像と、それを並べる HTML を書き出します",
                                    "選んだフォルダの中に新しいフォルダを作って書きます。開いている画像は変えません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("output-folder", "書き出す先のフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                    True, None, GObject.ParamFlags.READWRITE)
        fmt = Gimp.Choice.new()
        fmt.add("png", 0, "PNG", "劣化しない。透明を残せます")
        fmt.add("jpeg", 1, "JPEG", "写真向き。透明な部分は白になります")
        fmt.add("webp", 2, "WebP", "Web 向き。透明を残せます")
        procedure.add_choice_argument("format", "画像の形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("quality", "品質（JPEG・WebP）", None, 1, 100, 85, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("title", "ページの題名（空なら画像の名前）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Slice.__gtype__, sys.argv)
