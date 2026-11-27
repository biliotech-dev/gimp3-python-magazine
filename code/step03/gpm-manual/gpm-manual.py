#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-47：スクリーンショットと説明から、手順書（PDF と Markdown）を作る

すること
- 手順のファイル（1 行 1 手順で「画像の名前 | 説明」）の順に、入力のフォルダのスクリーンショットを読む
- 画像を縮め、左上（または「画像の名前@x,y」の位置）に番号の丸を描いて step-01.png … に書き出す
- 1 手順 1 ページ（A4・150dpi）に、見出し・画像・説明を置いた PDF（manual.pdf）と、Markdown（manual.md）を作る
- 説明の枠は、縦長の画面でもページの余白の中に入れる。説明の字が枠に入らなければ 32→28→24px と小さくし、それでも入らなければ止める
- 最初は「見るだけ」：何も書かずに、手順の一覧（画像の大きさ・番号の位置・説明）を返す

セキュリティと決まり
- 元の画像は変えない。保存先の中に新しいフォルダ（題名。同じ名前があれば「題名 (2)」）を作り、その中にだけ書く（T05）
- 保存先は入力の外だけ。入れ子は断る。画像の名前はフォルダの中のファイルの名前だけで、リンクは断る（T04）
- 画像は先頭を読んで大きさを確かめてから開く。手順は 50 個・ファイルは 64KB・説明は 200 文字まで（入力の上限）
- Markdown の説明は、HTML やリンクとして動かないように記号を文字として書く。Exif などのメタデータは入れない
- ネットにつながない。外部コマンドを呼ばない
"""
import os
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, Gio, GLib, GObject

from gpm_core import batch, gimp_io, manual as M, metaedit, text
from gpm_core.safety import child_no_link, safe_filename
from gpm_core.strictjson import RecipeError, read_text_file

PLUG_IN_PROC = "plug-in-gpm-manual"
PLUG_IN_BINARY = "gpm-manual"
FONT = "Noto Sans CJK JP Regular"
BADGE = "#d0021b"
MAX_FILE_BYTES = 50 * 1024 * 1024


def load_steps(path):
    if path is None:
        raise M.ManualError("手順のファイルを選んでください")
    try:
        return M.parse_steps(read_text_file(path, M.MAX_STEPS_BYTES))
    except RecipeError as e:
        raise M.ManualError(str(e).replace("レシピ", "手順のファイル")) from None
    except UnicodeDecodeError:
        raise M.ManualError("手順のファイルは UTF-8 で保存してください") from None


def source_path(src: Path, name: str) -> Path:
    p = child_no_link(src, name)
    if not p.is_file():
        raise M.ManualError(f"入力のフォルダに「{name}」がありません")
    if p.stat().st_size > MAX_FILE_BYTES:
        raise M.ManualError(f"「{name}」が大きすぎます（50MB まで）")
    return p


def get_font(name):
    font = Gimp.Font.get_by_name(text.check_font_name("書体", name))
    if font is None:
        raise M.ManualError(f"書体「{name}」が見つかりません")
    return font


def draw_badge(img, n: int, cx: int, cy: int, d: int, font) -> None:
    """赤い丸に白い番号を描いて、画像を 1 枚にまとめる。"""
    layer = Gimp.Layer.new(img, "番号", img.get_width(), img.get_height(),
                           Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    Gimp.context_push()
    try:
        img.select_ellipse(Gimp.ChannelOps.REPLACE, cx - d // 2, cy - d // 2, d, d)
        Gimp.context_set_foreground(Gegl.Color.new(BADGE))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.Selection.none(img)
    finally:
        Gimp.context_pop()
    t = Gimp.TextLayer.new(img, str(n), font, round(d * 0.6), Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#ffffff"))
    t.set_offsets(cx - t.get_width() // 2, cy - t.get_height() // 2)
    img.flatten()


def add_text(page, s, font, size, x, y, w=None, h=None):
    t = Gimp.TextLayer.new(page, s, font, size, Gimp.Unit.pixel())
    page.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    if w:
        t.resize(w, h)                      # 決まった幅の箱にして、長い説明を折り返す
    t.set_offsets(x, y)
    return t


def text_height(s, font, size, width) -> int:
    """折り返した説明の字が、上から何 px まであるか（高さに余裕のある別の画像に書いて、字の形の選択範囲で測る）。"""
    tmp = Gimp.Image.new(width, 2400, Gimp.ImageBaseType.RGB)
    try:
        t = add_text(tmp, s, font, size, 0, 0, width, 2400)
        tmp.select_item(Gimp.ChannelOps.REPLACE, t)
        _, nonempty, _, _, _, y2 = Gimp.Selection.bounds(tmp)
        return y2 if nonempty else 0
    finally:
        tmp.delete()


def desc_size(desc: str, font) -> tuple:
    """説明が枠（DESC_H）に入る字の大きさと、そのときの高さ。いちばん小さくしても入らなければ止める。"""
    width = M.PAGE[0] - 2 * M.MARGIN
    for size in M.DESC_SIZES:
        need = text_height(desc, font, size, width)
        if need <= M.DESC_H - 8:
            return size, need
    raise M.ManualError(f"説明が長くて、ページの枠（高さ {M.DESC_H}px）に入りません（{M.DESC_SIZES[-1]}px の字で {need}px）")


def make_page(shot, i: int, desc: str, font):
    w, h = shot.get_width(), shot.get_height()
    x, y, pw, ph = M.page_layout(w, h)
    page = Gimp.Image.new(*M.PAGE, Gimp.ImageBaseType.RGB)
    page.set_resolution(M.PAGE_DPI, M.PAGE_DPI)
    gimp_io.add_rect_layer(page, None, "紙", 0, 0, *M.PAGE, "#ffffff")
    add_text(page, f"手順 {i}", font, 48, M.MARGIN, M.MARGIN)
    layer = Gimp.Layer.new_from_drawable(shot.get_layers()[0], page)
    page.insert_layer(layer, None, 0)
    if (pw, ph) != (w, h):
        layer.scale(pw, ph, False)
    layer.set_offsets(x, y)
    size, need = desc_size(desc, font)
    bx, by, bw, bh = M.desc_box(w, h)
    add_text(page, desc, font, size, bx, by, bw, bh)
    page.flatten()
    return page, size, (by, need, by + bh)


def new_folder(dst: Path, title: str) -> Path:
    """保存先の中に、新しいフォルダを作る（同じ名前があれば「題名 (2)」）。自分だけが書ける形で作る。"""
    base = safe_filename(title, default="manual")
    for i in range(1, 1000):
        p = dst / (base if i == 1 else f"{base} ({i})")
        try:
            os.mkdir(p, 0o700)
            return p
        except FileExistsError:
            continue
    raise M.ManualError("保存先のフォルダの名前を決められませんでした")


def export_pdf(pages, path: Path) -> None:
    proc = Gimp.get_pdb().lookup_procedure("file-pdf-export-multi")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_core_object_array("images", pages)
    cfg.set_property("uri", Gio.File.new_for_path(str(path)).get_uri())
    cfg.set_property("fill-background-color", True)
    if proc.run(cfg).index(0) != Gimp.PDBStatusType.SUCCESS:
        raise M.ManualError("PDF の書き出しに失敗しました")


def run_manual(src_dir, steps_file, dst_dir, title, mode, long_edge, font_name):
    if mode not in M.MODES:
        raise M.ManualError("選び方がちがいます")
    title = M.check_title(title)
    steps = load_steps(steps_file)
    src, dst = batch.check_folders(src_dir, dst_dir)
    font = get_font(font_name)
    plan, sizes = [], []
    for i, st in enumerate(steps, 1):
        img, info = gimp_io.open_checked(source_path(src, st.name))
        try:
            w0, h0 = img.get_width(), img.get_height()
        finally:
            img.delete()
        w, h = M.fit(w0, h0, long_edge)
        M.badge_center(st, w0, h0, w, h, M.badge_size(w, h))       # 番号の位置が画像の外なら、ここで止まる
        sizes.append((w0, h0, w, h))
        plan.append(M.describe(i, st, (w0, h0), (w, h)))
    if mode == "preview":
        return None, plan
    folder = new_folder(dst, title)
    names = M.image_names(len(steps))
    pages, fits = [], []
    try:
        for i, (st, (w0, h0, w, h), name) in enumerate(zip(steps, sizes, names), 1):
            gimp_io.progress(i - 1, len(steps), f"手順 {i}/{len(steps)}: {st.name}")
            shot, _ = gimp_io.open_checked(source_path(src, st.name))
            try:
                gimp_io.apply_orientation(shot)
                gimp_io.to_rgb(shot)
                gimp_io.flatten_onto(shot, "#FFFFFF")
                gimp_io.scale_to(shot, w, h)
                gimp_io.strip_metadata(shot)
                d = M.badge_size(w, h)
                draw_badge(shot, i, *M.badge_center(st, w0, h0, w, h, d), d, font)
                gimp_io.export_image(shot, folder / name, "png")
                page, size, (top, need, bottom) = make_page(shot, i, st.desc, font)
                pages.append(page)
                fits.append(f"手順 {i} の説明：{size}px の字で {need}px（枠 {top}〜{bottom}px・ページの高さ {M.PAGE[1]}px）")
            finally:
                shot.delete()
        export_pdf(pages, folder / "manual.pdf")
        metaedit.write_new_bytes(folder, "manual.md", M.render_markdown(title, steps, names).encode("utf-8"))
    finally:
        for p in pages:
            p.delete()
        os.chmod(folder, 0o700)
    gimp_io.progress(len(steps), len(steps), "完了")
    return folder, plan + fits + [f"→ {folder.name}/{n}" for n in names + ["manual.pdf", "manual.md"]]


def run(procedure, config, data):
    names = ["input-folder", "steps-file", "output-folder", "title", "mode", "long-edge", "font"]
    if config.get_property("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "手順書を作る", names, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        folder, plan = run_manual(gimp_io.gfile_to_path(g("input-folder")), gimp_io.gfile_to_path(g("steps-file")),
                                  gimp_io.gfile_to_path(g("output-folder")), g("title"), g("mode"),
                                  g("long-edge"), g("font"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if folder is None:
        Gimp.message(f"見るだけ（何も書いていません）：{len(plan)} 個の手順")
    else:
        Gimp.message(f"手順書を作りました：{folder.name}（manual.pdf・manual.md・手順の画像）")
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, folder.name if folder else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, plan))
    return rv


class Manual(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("スクリーンショットから手順書を作る（PDF・Markdown）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("手順のファイルの順に、番号の丸をつけた画像と説明を並べた PDF と Markdown を作ります",
                                    "元の画像は変えません。保存先の中に新しいフォルダを作って書きます。最初は見るだけです。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                    Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("input-folder", "スクリーンショットのフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("steps-file", "手順のファイル（1 行に「画像の名前 | 説明」）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "保存先のフォルダ（入力の外）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("title", "題名（フォルダの名前にもなる）", None, "手順書", GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(M.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", GObject.ParamFlags.READWRITE)
        lo, hi, default = M.LONG_EDGE
        procedure.add_int_argument("long-edge", "手順の画像の長い辺（px）", None, lo, hi, default, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("font", "書体の名前", None, FONT, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("folder", "作ったフォルダの名前（見るだけでは空）", None, "",
                                          GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("plan", "手順の一覧と、書いたファイル", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Manual.__gtype__, sys.argv)
