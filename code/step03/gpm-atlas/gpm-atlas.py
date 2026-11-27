#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-57：レイヤーを並べて、スプライトシート（テクスチャアトラス）と JSON を作る

すること
- 開いている画像の、いちばん上の階層の見えているレイヤーを、1 枚ずつスプライトにする（名前はレイヤーの名前）
- 透明な所を切り落とし（選べる）、あいだとまわりに透明な余白をつけて、1 枚の PNG に並べる
- 並べた場所・切り落とした位置・元の大きさを、PixiJS の Spritesheet の例と同じ形の JSON に書く
- 「作って書き出す」にすると、PNG と JSON を別の名前で書き出す（上書きしない）

セキュリティと決まり
- 開いている画像は変えない。保存先のフォルダの直下にだけ書く（T05）
- できあがりの大きさは、選んだ最大（2048・4096・8192）と check_image_size に通す（T03）
- JSON は json.dumps で書き、書いたあと json.loads と validate() で読み返して確かめる。eval・pickle は使わない（T07）
- PNG には Exif・XMP・文字の情報を入れない（T09）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import __version__, atlas as A, export, gimp_io, text
from gpm_core.safety import check_image_size, chosen_base

PROC = "plug-in-gpm-atlas"
PLUG_IN_BINARY = "gpm-atlas"
FIELDS = ["padding", "trim", "power-of-two", "max-size", "output-folder", "name", "mode"]
FMT = "R'G'B'A u8"


def read_layer(image, layer):
    """レイヤー 1 枚を、キャンバスの大きさの RGBA の画素にする（元の画像は変えない）。"""
    img = gimp_io.layer_to_image(image, layer, "canvas")
    try:
        gimp_io.to_rgb(img)
        if img.get_precision() != Gimp.Precision.U8_NON_LINEAR:
            img.convert_precision(Gimp.Precision.U8_NON_LINEAR)
        lay = img.get_layers()[0]
        if not lay.has_alpha():
            lay.add_alpha()
        w, h = img.get_width(), img.get_height()
        return bytes(lay.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    finally:
        img.delete()


def crop(px, w, s):
    rows = [px[((s.ty + y) * w + s.tx) * 4:((s.ty + y) * w + s.tx + s.tw) * 4] for y in range(s.th)]
    return b"".join(rows)


def read_sprites(image, trim):
    w, h = image.get_width(), image.get_height()
    check_image_size(w, h)
    layers = gimp_io.walk_layers(image, "top")
    A.check_names([n for n, _ in layers])
    sprites, pixels = [], {}
    for name, layer in layers:
        px = read_layer(image, layer)
        box = A.trim_box(px[3::4], w, h, trim)
        if box is None:
            raise A.AtlasError(f"レイヤー「{name}」には何も描かれていません")
        s = A.Sprite(name, w, h, *box)
        sprites.append(s)
        pixels[name] = crop(px, w, s)
    return sprites, pixels


def build(places, W, H, pixels):
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    img.undo_disable()
    for p in places:
        s = p.sprite
        layer = Gimp.Layer.new(img, s.name, s.tw, s.th, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
        img.insert_layer(layer, None, 0)
        layer.set_offsets(p.x, p.y)
        buf = layer.get_buffer()
        buf.set(Gegl.Rectangle.new(0, 0, s.tw, s.th), FMT, pixels[s.name])
        buf.flush()
    img.resize(W, H, 0, 0)
    base = Gimp.Layer.new(img, "アトラス", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, len(places))            # いちばん下に透明なレイヤー（大きさを W×H にする）
    img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    img.undo_enable()
    return img


def make(image, padding, trim, pot, max_size, out_dir, name, mode):
    if mode not in A.MODES:
        raise A.AtlasError("することの選び方がちがいます")
    if max_size not in A.MAX_SIDES:
        raise A.AtlasError("最大の大きさの選び方がちがいます")
    name = text.check_user_text("保存する名前", name, 60)
    sprites, pixels = read_sprites(image, trim)
    places, W, H = A.pack(sprites, padding, A.MAX_SIDES[max_size], pot)
    check_image_size(W, H)
    out = A.describe(places, W, H, padding, trim)
    if mode == "preview":
        return [], out
    if out_dir is None:
        raise A.AtlasError("保存先のフォルダを選んでください")
    dst = chosen_base(out_dir)
    targets = []
    img = build(places, W, H, pixels)
    try:
        targets.append(export.reserve_output(dst, f"{name}.png"))
        gimp_io.export_image(img, targets[0], "png")
        doc = A.to_json(places, W, H, targets[0].name, __version__)
        targets.append(export.reserve_output(dst, f"{targets[0].stem}.json"))
        targets[1].write_text(doc, encoding="utf-8", newline="\n")
        info = A.load(targets[1].read_text(encoding="utf-8"))       # 書いたものを読み返して確かめる
    except Exception:
        for t in targets:
            export.release_output(t)
        raise
    finally:
        img.delete()
    out.append(f"JSON を読み返しました：スプライト {info['frames']} 枚・{info['w']}×{info['h']}px")
    return targets, out + [f"→ {t.name}" for t in targets]


def run(procedure, run_mode, image, drawables, config, data):
    interactive = run_mode == Gimp.RunMode.INTERACTIVE
    if interactive and not gimp_io.show_dialog(procedure, config, "スプライトシート", FIELDS, PLUG_IN_BINARY):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    g = config.get_property
    try:
        targets, out = make(image, g("padding"), g("trim"), g("power-of-two"), g("max-size"),
                            gimp_io.gfile_to_path(g("output-folder")), g("name"), g("mode"))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if interactive:
        Gimp.message("\n".join(out))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRING, targets[0].name if targets else ""))
    rv.insert(2, GObject.Value(GObject.TYPE_STRV, out))
    return rv


class Atlas(Gimp.PlugIn):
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
        procedure.set_menu_label("スプライトシート（アトラスと JSON）...")
        procedure.add_menu_path("<Image>/File/GPM")              # 新しいファイルを書き出すので「ファイル」
        procedure.set_documentation("見えているレイヤーを 1 枚の PNG に並べ、場所を JSON に書きます",
                                    "開いている画像は変えません。最初は見るだけです。書き出すときは別の名前で保存します。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        rw = GObject.ParamFlags.READWRITE
        procedure.add_int_argument("padding", "あいだとまわりの透明な余白（px）", None,
                                   A.PADDING[0], A.PADDING[1], A.PADDING[2], rw)
        procedure.add_boolean_argument("trim", "まわりの透明な所を切り落とす", None, True, rw)
        procedure.add_boolean_argument("power-of-two", "縦横を 2 の累乗（64・128・256…）にする", None, False, rw)
        size = Gimp.Choice.new()
        for i, k in enumerate(A.MAX_SIDES):
            size.add(k, i, f"{k}px まで", "")
        procedure.add_choice_argument("max-size", "アトラスの最大の大きさ", None, size, "4096", rw)
        procedure.add_file_argument("output-folder", "保存先のフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, rw)
        procedure.add_string_argument("name", "保存する名前（.png と .json がつく）", None, "スプライト", rw)
        mode = Gimp.Choice.new()
        for i, (k, label) in enumerate(A.MODES.items()):
            mode.add(k, i, label, "")
        procedure.add_choice_argument("mode", "すること", None, mode, "preview", rw)
        procedure.add_string_return_value("file", "書き出した PNG の名前（見るだけでは空）", None, "", rw)
        procedure.add_string_array_return_value("lines", "結果の文", None, rw)
        return procedure


Gimp.main(Atlas.__gtype__, sys.argv)
