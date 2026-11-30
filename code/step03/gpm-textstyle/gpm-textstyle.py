#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-20：文字のスタイル（Photoshop の段落スタイル・文字スタイルの代わり）

すること
- フォント・大きさ・色・字間・行間・字下げ・そろえ方の組み合わせ（スタイル）を、たくさんの文字レイヤーに 1 回でかける
- 決まった 2 つのスタイルか、JSON のファイル（.gpm-textstyle.json）から選ぶ
- 文字レイヤー 1 つのスタイルを、JSON のファイルに書いて、人に渡せるようにする

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- 大きさは画素（px）で持つ。保存するとき、pt などは画像の解像度で px に直す
- 一部だけ書式を変えた文字レイヤー（マークアップ）と、中身をロックした文字レイヤーは、変えずに飛ばす
- ファイルは上書きしない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, gimp_io, layerstyle, safety, textstyle

PROC_APPLY = "plug-in-gpm-textstyle"
PROC_SAVE = "plug-in-gpm-textstyle-save"
PLUG_IN_BINARY = "gpm-textstyle"
CHOICES = {k: s["name"] for k, s in textstyle.BUILTIN.items()}
CHOICES["file"] = "ファイルから読む"
TARGETS = {"selected": "選んだ文字レイヤー", "all": "画像の中の全部の文字レイヤー"}
JUSTIFY = {"left": Gimp.TextJustification.LEFT, "right": Gimp.TextJustification.RIGHT,
           "center": Gimp.TextJustification.CENTER, "fill": Gimp.TextJustification.FILL}


def short_name(layer):
    return safety.clean_text(layer.get_name(), "?")[:40]


def all_layers(items):
    for it in items:
        yield it
        if it.is_group():
            yield from all_layers(it.get_children())


def locked_by(layer):
    """中身のロックで守られていれば、その持ち主（自分か、上のグループ）を返す。GIMP の画面と同じく、親のロックも見る。"""
    item = layer
    while item is not None:
        if item.get_lock_content():
            return item
        item = item.get_parent()
    return None


def load_style(choice, gfile):
    if choice != "file":
        return textstyle.check(textstyle.BUILTIN[choice])
    path = gimp_io.gfile_to_path(gfile)
    if path is None:
        raise ValueError("スタイルのファイル（.gpm-textstyle.json）を選んでください")
    return textstyle.load_file(path)


def apply_one(layer, style, font):
    if font is not None:
        layer.set_font(font)
    if "size_px" in style:
        layer.set_font_size(style["size_px"], Gimp.Unit.pixel())    # いつも画素で（pt だと解像度で変わる）
    if "color" in style:
        layer.set_color(Gegl.Color.new(style["color"]))
    if "letter_spacing" in style:
        layer.set_letter_spacing(style["letter_spacing"])
    if "line_spacing" in style:
        layer.set_line_spacing(style["line_spacing"])
    if "indent" in style:
        layer.set_indent(style["indent"])
    if "justify" in style:
        layer.set_justification(JUSTIFY[style["justify"]])


def apply(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "文字のスタイルをかける", ["style", "style-file", "target"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        style = load_style(g("style"), g("style-file"))             # かける前に、全部の値を確かめる
        font = None
        if "font" in style:
            font = Gimp.Font.get_by_name(style["font"])
            if font is None:
                raise ValueError(f"フォント「{style['font']}」が、この GIMP に入っていません。何も変えていません")
        pool = all_layers(image.get_layers()) if g("target") == "all" else iter(drawables)
        texts = [it for it in pool if isinstance(it, Gimp.TextLayer)]
        if not texts:
            raise ValueError("文字レイヤーがありません（選ぶときは、文字レイヤーを選んでください）")
        if len(texts) > textstyle.MAX_LAYERS:
            raise ValueError(f"文字レイヤーが多すぎます（{len(texts)} 個。{textstyle.MAX_LAYERS} 個まで）")
        done, skipped, boxed = [], [], []
        image.undo_group_start()
        try:
            for layer in texts:
                owner = locked_by(layer)                           # 自分か、上のグループのロック
                if owner is not None:
                    why = "中身がロックされている" if owner == layer else f"グループ「{short_name(owner)}」の中身がロックされている"
                    skipped.append(f"「{short_name(layer)}」：{why}ので、変えていません")
                    continue
                if layer.get_markup():                             # 一部だけ書式を変えた文字は、そこが変わらない
                    skipped.append(f"「{short_name(layer)}」：一部だけ書式を変えた文字なので、変えていません")
                    continue
                before = (layer.get_width(), layer.get_height(), layer.get_font_size()[0])
                apply_one(layer, style, font)
                after = (layer.get_width(), layer.get_height(), layer.get_font_size()[0])
                if before[2] != after[2] and before[:2] == after[:2]:
                    boxed.append(short_name(layer))
                done.append(short_name(layer))
        finally:
            image.undo_group_end()
        if done:
            lines = [f"{len(done)} 個の文字レイヤーに、スタイル「{style['name']}」をかけました"] + textstyle.describe(style)
        else:                                                      # 全部飛ばしたときは、かけた形の文にしない
            how = "1 個を飛ばしました" if len(skipped) == 1 else f"{len(skipped)} 個とも飛ばしました"
            lines = [f"どの文字レイヤーも変えていません（{how}）"]
        lines += skipped
        if boxed:
            lines.append("大きさを変えても、レイヤーの大きさが変わりませんでした（決まった大きさの箱の文字です）。"
                         "文字が切れていないか確かめてください：" + "・".join(boxed))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def read_style(image, layer, name):
    if layer.get_markup():
        raise ValueError("一部だけ書式を変えた文字からは、スタイルを作れません（どの書式を書くか決められません）")
    size, unit = layer.get_font_size()
    _ok, _xres, yres = image.get_resolution()
    just = {v: k for k, v in JUSTIFY.items()}.get(layer.get_justification(), "left")
    return textstyle.check({
        "format": textstyle.FORMAT, "version": textstyle.VERSION, "name": name,
        "font": layer.get_font().get_name(),
        "size_px": round(textstyle.to_px(size, unit.get_factor(), yres), 2),     # pt などは解像度で px に直す
        "color": layerstyle.linear_to_hex(tuple(layer.get_color().get_rgba())[:3]),
        "letter_spacing": round(layer.get_letter_spacing(), 2), "line_spacing": round(layer.get_line_spacing(), 2),
        "indent": round(layer.get_indent(), 2), "justify": just})


def save(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "文字のスタイルを保存する", ["style-name", "output-folder"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        if len(drawables) != 1 or not isinstance(drawables[0], Gimp.TextLayer):
            raise ValueError("スタイルを取り出す文字レイヤーを 1 つだけ選んでください")
        out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        style = read_style(image, drawables[0], g("style-name"))
        body = textstyle.dump(style)
        textstyle.load_text(body)                                     # 書く前に、自分で読み直せるかを確かめる
        target = export.reserve_output(out_dir, textstyle.file_name(style["name"]))
        try:
            target.write_text(body, encoding="utf-8")
        except Exception:
            export.release_output(target)
            raise
        lines = [f"スタイル「{style['name']}」を {target.name} に書きました"] + textstyle.describe(style)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, target.name))
    return rv


class TextStyle(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_APPLY, PROC_SAVE]

    def do_create_procedure(self, name):
        if name == PROC_APPLY:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, apply, None)
            procedure.set_menu_label("文字のスタイルをかける...")
            procedure.add_menu_path("<Image>/Image/GPM")          # 開いている画像を変えるツールは「画像」
            procedure.set_documentation("フォント・大きさ・色などの組み合わせを、たくさんの文字レイヤーに 1 回でかけます",
                                        "一部だけ書式を変えた文字と、中身をロックした文字は飛ばします。", None)
        elif name == PROC_SAVE:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, save, None)
            procedure.set_menu_label("文字のスタイルを保存する...")
            procedure.add_menu_path("<Image>/File/GPM")           # ファイルを書くツールは「ファイル」
            procedure.set_documentation("文字レイヤーのスタイルを、JSON のファイルに書きます", "上書きしません。", None)
        else:
            return None
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_attribution("GPM", "GPM", "2026")
        if name == PROC_APPLY:
            choice = Gimp.Choice.new()
            for i, (k, label) in enumerate(CHOICES.items()):
                choice.add(k, i, label, "")
            procedure.add_choice_argument("style", "スタイル", None, choice, "heading", GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("style-file", "スタイルのファイル（「ファイルから読む」のとき）", None,
                                        Gimp.FileChooserAction.OPEN, True, None, GObject.ParamFlags.READWRITE)
            target = Gimp.Choice.new()
            for i, (k, label) in enumerate(TARGETS.items()):
                target.add(k, i, label, "")
            procedure.add_choice_argument("target", "かける先", None, target, "selected", GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        else:
            procedure.add_string_argument("style-name", "スタイルの名前", None, "my-style", GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("output-folder", "書くフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_string_return_value("file", "書いたファイルの名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(TextStyle.__gtype__, sys.argv)
