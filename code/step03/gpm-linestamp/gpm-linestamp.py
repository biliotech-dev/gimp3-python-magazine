#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-55：LINE スタンプの規格で書き出す

すること
- 開いている画像の、いちばん上の階層の見えているレイヤーを、上から順に 01.png、02.png… にする
- 1 枚ずつ、絵のある所（透明でない所）だけを切り出し、余白を残して最大 370×320px に縮める
- 大きさは偶数にそろえる。大きくはしない（ぼやけるので）
- 選んだ番号の絵から、メイン画像（240×240）とタブ画像（96×74）も作る
- 「作って書き出す」にすると、main.png・tab.png・01.png… を入れた ZIP と、一覧の PNG を書き出す（上書きしない）
- 背景が残っている（四すみが不透明な）レイヤーや、枚数が 8・16・24・32・40 でないときは断る

セキュリティと決まり
- 開いている画像は変えない。保存先のフォルダの直下にだけ書く（T04・T05）
- 1 枚の大きさは check_image_size に通す。1 個 1MB・ZIP 60MB を超えたら断る（T05）
- 絵の権利・審査の決まり（ほかのアプリの名前・広告など）は確かめない。記事に書く（T16）
- ネットにつながない。LINE に送らない。外部コマンドを呼ばない。AI は使わない
"""
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, linestamp as L, text
from gpm_core.safety import check_image_size, chosen_base

PROC = "plug-in-gpm-linestamp"
PLUG_IN_BINARY = "gpm-linestamp"
FIELDS = ["count", "main", "tab", "margin", "output-folder", "name", "mode"]
FMT = "R'G'B'A u8"
SHEET_BACK = "#c8c8c8"           # 一覧の地の色（透明な所が分かるように）
SHEET_CELL = "#ffffff"           # 一覧で、画像の大きさを示す白い四角


def read_rgba(img):
    layer = img.get_layers()[0]
    if not layer.has_alpha():
        layer.add_alpha()
    w, h = img.get_width(), img.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def copy_layer(image, layer):
    """レイヤー 1 枚を、キャンバスの大きさの新しい画像（RGB・8bit）にする。"""
    img = gimp_io.layer_to_image(image, layer, "canvas")
    gimp_io.to_rgb(img)
    if img.get_precision() != Gimp.Precision.U8_NON_LINEAR:
        img.convert_precision(Gimp.Precision.U8_NON_LINEAR)
    return img


def read_layers(image, count):
    w, h = image.get_width(), image.get_height()
    check_image_size(w, h)
    layers = gimp_io.walk_layers(image, "top")
    L.check_count(len(layers), count)
    out = []
    for i, (label, layer) in enumerate(layers, 1):
        img = copy_layer(image, layer)
        try:
            px = read_rgba(img)
        finally:
            img.delete()
        if L.has_background(px, w, h):
            raise L.StampError(f"{i:02d}（{label}）は背景が残っています。四すみが透明になるようにしてください")
        box = L.alpha_bbox(px, w, h)
        if box is None:
            raise L.StampError(f"{i:02d}（{label}）は何も描かれていません")
        out.append((label, layer, box))
    return out


def render(image, layer, box, f):
    """絵のある所を切り出し、縮めて、余白をつけた新しい画像（72dpi）。"""
    img = copy_layer(image, layer)
    try:
        bx, by, bw, bh = box
        img.crop(bw, bh, bx, by)
        gimp_io.scale_to(img, f.sw, f.sh)
        img.resize(f.W, f.H, f.ox, f.oy)
        for lay in img.get_layers():
            lay.resize_to_image_size()
        img.set_resolution(72.0, 72.0)
    except Exception:
        img.delete()
        raise
    return img


def sheet(parts):
    """一覧の画像：白い四角が画像の大きさ、灰色は外。上 2 つがメインとタブ、そのあとに 01〜。"""
    cols, cw, ch, gap = 4, L.STICKER_MAX[0], L.STICKER_MAX[1], 10
    rows = 1 + (len(parts) - 2 + cols - 1) // cols
    W, H = cols * (cw + gap) + gap, rows * (ch + gap) + gap
    out = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    out.undo_disable()
    gimp_io.add_rect_layer(out, None, "地", 0, 0, W, H, SHEET_BACK)
    for k, (name, img) in enumerate(parts):
        slot = k if k < 2 else k + 2
        x, y = gap + (slot % cols) * (cw + gap), gap + (slot // cols) * (ch + gap)
        gimp_io.add_rect_layer(out, None, name + "の大きさ", x, y, img.get_width(), img.get_height(), SHEET_CELL)
        lay = Gimp.Layer.new_from_drawable(img.get_layers()[0], out)
        out.insert_layer(lay, None, 0)
        lay.set_offsets(x, y)
    out.undo_enable()
    return out


def make(image, count, main, tab, margin, out_dir, name, mode):
    if mode not in L.MODES:
        raise L.StampError("することの選び方がちがいます")
    name = text.check_user_text("保存する名前", name, 60)
    items = read_layers(image, count)
    mi, ti = L.pick(count, main, "メイン"), L.pick(count, tab, "タブ")
    fits = [L.fit(b[2], b[3], L.STICKER_MAX, margin, False) for _, _, b in items]
    mfit = L.fit(items[mi][2][2], items[mi][2][3], L.MAIN, margin, True)
    tfit = L.fit(items[ti][2][2], items[ti][2][3], L.TAB, L.TAB_MARGIN, True)
    out = L.describe(count, fits, [lab for lab, _, _ in items], mi, ti, margin)
    out.append(f"main.png：240×240（絵 {mfit.sw}×{mfit.sh}）・tab.png：96×74（絵 {tfit.sw}×{tfit.sh}）")
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise L.StampError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    jobs = [("main.png", items[mi], mfit), ("tab.png", items[ti], tfit)]
    jobs += [(f"{i:02d}.png", it, f) for i, (it, f) in enumerate(zip(items, fits), 1)]
    tmp = Path(tempfile.mkdtemp(prefix="gpm-linestamp-"))
    imgs, files, targets = [], {}, []
    try:
        for fname, (_, layer, box), f in jobs:
            img = render(image, layer, box, f)
            imgs.append((fname, img))
            gimp_io.export_image(img, tmp / fname, "png", keep_color_profile=False)
            files[fname] = (tmp / fname).read_bytes()
        out += L.check_files(files)
        data = L.make_zip(files, count)
        targets.append(export.reserve_output(dst, f"{name}.zip"))
        targets[0].write_bytes(data)
        targets.append(export.reserve_output(dst, f"{targets[0].stem}_一覧.png"))
        sh = sheet(imgs)
        try:
            gimp_io.flatten_onto(sh, SHEET_BACK)
            gimp_io.export_image(sh, targets[1], "png")
        finally:
            sh.delete()
    except Exception:
        for t in targets:
            export.release_output(t)
        raise
    finally:
        for _, img in imgs:
            img.delete()
        shutil.rmtree(tmp, ignore_errors=True)
    out.append(f"ZIP：{len(data):,} バイト（60MB まで）")
    return targets, out + [f"→ {t.name}" for t in targets]


def run(procedure, run_mode, image, drawables, config, data):
    interactive = run_mode == Gimp.RunMode.INTERACTIVE
    if interactive and not gimp_io.show_dialog(procedure, config, "LINE スタンプの書き出し", FIELDS, PLUG_IN_BINARY):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        targets, out = make(image, int(g("count")), g("main"), g("tab"), g("margin"),
                            gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, targets[0].name if targets else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class LineStamp(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_menu_label("LINE スタンプの書き出し...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("見えているレイヤーを 1 枚ずつ、LINE スタンプの大きさの PNG にして ZIP にまとめます",
                                    "開いている画像は変えません。最初は見るだけです。書き出すときは別の名前で保存します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        count = Gimp.Choice.new()
        for i, n in enumerate(L.COUNTS):
            count.add(str(n), i, f"{n} 個", "")
        procedure.add_choice_argument("count", "スタンプの個数（見えているレイヤーの枚数）", None, count, "8", rw)
        procedure.add_int_argument("main", "メイン画像にする番号", None, 1, 40, 1, rw)
        procedure.add_int_argument("tab", "タブ画像にする番号", None, 1, 40, 1, rw)
        procedure.add_int_argument("margin", "まわりの余白（px）", None, L.MARGIN[0], L.MARGIN[1], L.MARGIN[2], rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("name", "保存する名前（.zip がつく）", None, "スタンプ", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(L.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出した ZIP の名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(LineStamp.__gtype__, sys.argv)
