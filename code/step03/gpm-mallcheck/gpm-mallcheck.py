#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-50：モールごとの画像ルール（文字の量・枠・背景など）を、設定ファイルの値で目安チェックする

すること
- ルールのファイル（JSON。同梱の malls.json は楽天市場と Amazon のメイン画像）から、選んだモールの値を読む
- 文字の量：文字のレイヤーと選択範囲（画像に焼きこんだ文字やロゴを選んでおく）が、10×10 のマス目の何マスにかかるか
- 枠：4 辺のそれぞれで、端から内へ、そろった色の線が何本続くか（帯）。背景：端の画素。ほかに長辺とアニメーション GIF
- 「マス目と帯の印を足す」にすると、かかったマスと帯を、グループ 1 つで足す

セキュリティと決まり
- 開いている画像は変えない。読むのは複製。足すのは「モールの目安」のグループ 1 つだけ（T05）
- ルールのファイルは 32KB まで。同じ項目の 2 回書き・知らない項目・文字で書いた数・http の出典は断る
- 結果は目安で、「合格」とは書かない。モールの判定のしかたとは同じではない（T17）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import gimp_io, mainimage as MI, mallrules as R, strictjson as SJ
from gpm_core.safety import check_image_size

PROC = "plug-in-gpm-mallcheck"
PLUG_IN_BINARY = "gpm-mallcheck"
FIELDS = ["rules-file", "mall", "count-selection", "mode"]
FMT = "R'G'B'A u8"
BUNDLED = Path(__file__).resolve().parent / "malls.json"


class Lines:
    """端から内へ並べた線（RGBA）。必要になった線だけを作る。"""

    def __init__(self, px, w, h, side, limit):
        self.px, self.w, self.h, self.side, self.n = px, w, h, side, limit

    def __len__(self):
        return self.n

    def __getitem__(self, d):
        px, w, h = self.px, self.w, self.h
        if self.side in ("上", "下"):
            y = d if self.side == "上" else h - 1 - d
            return px[y * w * 4:(y + 1) * w * 4]
        x = d if self.side == "左" else w - 1 - d
        return b"".join(px[(y * w + x) * 4:(y * w + x) * 4 + 4] for y in range(h))


def load_rules(path):
    p = path or BUNDLED
    if p.is_symlink() or not p.is_file():
        raise R.MallRuleError("ルールのファイルが見つかりません（リンクは使えません）")
    try:
        text = SJ.read_text_file(p, R.MAX_BYTES)
    except SJ.RecipeError as e:
        raise R.MallRuleError(str(e).replace("レシピ", "ルールのファイル")) from None
    except UnicodeDecodeError:
        raise R.MallRuleError("ルールのファイルが UTF-8 ではありません") from None
    return R.parse_rules(text)


def read_picture(image):
    W, H = image.get_width(), image.get_height()
    check_image_size(W, H)
    tmp = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    try:
        layer = Gimp.Layer.new_from_visible(image, tmp, "見えている状態")
        tmp.insert_layer(layer, None, 0)
        if not layer.has_alpha():
            layer.add_alpha()
        buf = layer.get_buffer()
        get = lambda x, y, w, h: bytes(buf.get(Gegl.Rectangle.new(x, y, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        edge = get(0, 0, W, 1) + get(0, H - 1, W, 1) + get(0, 1, 1, H - 2) + get(W - 1, 1, 1, H - 2)
        s = MI.analysis_scale(W, H)
        if s > 1:
            Gimp.context_push()
            try:
                Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
                tmp.scale(W // s, H // s)
            finally:
                Gimp.context_pop()
            buf = tmp.get_layers()[0].get_buffer()
        w, h = W // s, H // s
        whole = bytes(buf.get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
        return edge, whole, w, h, s
    finally:
        tmp.delete()


def text_mask(image, use_selection, w, h, s):
    """文字のレイヤー（見えているもの）の字の形と、選択範囲を合わせた印（1 画素 1 バイト）。なければ None。"""
    dup = image.duplicate()
    try:
        if not use_selection:
            Gimp.Selection.none(dup)
        n = 0
        for layer, shown in gimp_io.walk_all_layers(dup):
            if shown and layer.is_text_layer():
                dup.select_item(Gimp.ChannelOps.ADD, layer)
                n += 1
        if Gimp.Selection.is_empty(dup):
            return None, n
        buf = dup.get_selection().get_buffer()
        return bytes(buf.get(Gegl.Rectangle.new(0, 0, w, h), 1.0 / s, "Y u8", Gegl.AbyssPolicy.NONE)), n
    finally:
        dup.delete()


def fill_rects(image, layer, rects, color):
    Gimp.Selection.none(image)
    for x, y, w, h in rects:
        image.select_rectangle(Gimp.ChannelOps.ADD, x, y, w, h)
    if not Gimp.Selection.is_empty(image):
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(color))
            layer.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()


def mark(image, mall, cells, bands, band_t, s):
    W, H = image.get_width(), image.get_height()
    n = mall.grid
    xs = [W * i // n for i in range(n + 1)]
    ys = [H * i // n for i in range(n + 1)]
    saved = Gimp.Selection.save(image)
    group = Gimp.GroupLayer.new(image, "モールの目安")
    image.insert_layer(group, None, 0)
    new = lambda name, op: Gimp.Layer.new(image, name, W, H, Gimp.ImageType.RGBA_IMAGE, op, Gimp.LayerMode.NORMAL)
    hit = new(f"文字がかかったマス {len(cells)} 個（水色）", 45.0)
    image.insert_layer(hit, group, 0)
    fill_rects(image, hit, [(xs[c], ys[r], xs[c + 1] - xs[c], ys[r + 1] - ys[r]) for r, c in cells], "#29b6f6")
    grid = new(f"{n}×{n} のマス目", 100.0)
    image.insert_layer(grid, group, 0)
    fill_rects(image, grid, [(x, 0, 1, H) for x in xs[1:-1]] + [(0, y, W, 1) for y in ys[1:-1]], "#9e9e9e")
    rects = []
    for side, b, t in zip(R.SIDES, bands, band_t):
        if b != "band":
            continue
        t = t * s
        rects.append({"上": (0, 0, W, t), "下": (0, H - t, W, t), "左": (0, 0, t, H), "右": (W - t, 0, t, H)}[side])
    if rects:
        band = new("帯（だいだい色の線で囲む）", 100.0)
        image.insert_layer(band, group, 0)
        k = max(3, min(W, H) // 150)
        for x, y, w, h in rects:
            fill_rects(image, band, [(x, y, w, k), (x, y + h - k, w, k), (x, y, k, h), (x + w - k, y, k, h)], "#ff9800")
    image.select_item(Gimp.ChannelOps.REPLACE, saved)
    image.remove_channel(saved)


def check(image, rules_path, key, use_selection, mode):
    if mode not in R.MODES:
        raise R.MallRuleError("することの選び方がちがいます")
    mall = R.pick(load_rules(rules_path), key)
    edge, whole, w, h, s = read_picture(image)
    depths = [h, h, w, w]
    found = [R.side_band(Lines(whole, w, h, side, d), max(1, int(d * R.SOLID_DEPTH))) for side, d in zip(R.SIDES, depths)]
    bands, band_t = R.settle_bands(found, depths)
    mask, n_text = text_mask(image, use_selection, w, h, s)
    cells = R.grid_cells(mask, w, h, mall.grid) if mask is not None else []
    f = image.get_file()
    lines, bad = R.judge(mall, image.get_width(), image.get_height(), len(cells) if mask is not None else None,
                         R.naive_text_pct(mask) if mask is not None else 0.0, bands, band_t,
                         MI.edge_stats(edge), f.get_basename() if f is not None else None,
                         len(image.get_layers()), s)
    lines.insert(1, f"文字のレイヤー {n_text} 枚" + ("・選択範囲も数えた" if use_selection and not Gimp.Selection.is_empty(image) else ""))
    if mode == "mark":
        image.undo_group_start()
        try:
            mark(image, mall, cells, bands, band_t, s)
        finally:
            image.undo_group_end()
        lines.insert(0, "「モールの目安」のグループに、マス目と、文字がかかったマスと、帯の印を足しました")
    return lines


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "モールの画像ルールの目安", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        lines = check(image, gimp_io.gfile_to_path(g("rules-file")), g("mall"), g("count-selection"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class MallCheck(Gimp.PlugIn):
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
        procedure.set_menu_label("モールの画像ルールの目安を測る...")
        procedure.add_menu_path("<Image>/Layer/GPM")              # 印のレイヤーを足すので「レイヤー」
        procedure.set_documentation("ルールのファイルの値で、文字の量（マス目）・枠・背景・長辺・アニメーション GIF の目安を出します",
                                    "既定は見るだけ。結果は目安で、モールの判定とは同じではありません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_file_argument("rules-file", "ルールのファイル（JSON。空なら同梱の malls.json）", None,
                                    Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("mall", "モールの名前（ファイルの中の名前）", None, "rakuten",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("count-selection", "選択範囲も文字として数える", None, True,
                                       GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(R.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(MallCheck.__gtype__, sys.argv)
