#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-28：フィルターを選ぶと、Python のコードが出る

すること
- GEGL のフィルターの名前と「名前=値」の設定から、Gimp.DrawableFilter で同じフィルターをかける Python のコードを作る
- そのフィルターで設定できるもの（型・範囲・選択肢・最初の値）を一覧にする
- 試しに、画像の複製に同じ設定でかけ、設定を読み戻して確かめる（開いている画像は変えない）
- 選べば、コードを .py のファイルに書く（上書きしない）

セキュリティと決まり
- フィルターの名前は GIMP が返した一覧にあるものだけ。設定は自分で読み（eval しない）、型・範囲・選択肢を確かめる
- 値は repr() でコードに入れ、作ったコードは ast で決まった形の行だけかを確かめる（コードへの差しこみを止める）
- 作ったコードは、このツールの中で動かさない（exec しない）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gegl, Gimp, GLib, GObject

from gpm_core import export, filtercode, gimp_io

PLUG_IN_PROC = "plug-in-gpm-filtercode"
PLUG_IN_BINARY = "gpm-filtercode"
GTYPES = {"gdouble": "double", "gint": "int", "guint": "uint", "gboolean": "boolean", "GeglColor": "color"}
MAX_LISTED = 20


def describe_pspecs(name):
    va = Gimp.DrawableFilter.operation_get_pspecs(name)
    out = []
    for p in (va.index(i) for i in range(va.length())):
        gtype = p.value_type.name
        d = {"name": p.name, "gtype": gtype, "type": GTYPES.get(gtype, "other")}
        if type(p).__name__ == "ParamChoice":
            d["type"] = "choice"
            d["choices"] = list(Gimp.param_spec_choice_get_choice(p).list_nicks())
            d["default"] = Gimp.param_spec_choice_get_default(p)
        elif d["type"] in ("double", "int", "uint"):
            d["min"], d["max"], d["default"] = p.minimum, p.maximum, p.get_default_value()
        elif d["type"] == "boolean":
            d["default"] = p.get_default_value()
        out.append(d)
    return out


def title_of(name):
    ok, names, values = Gimp.DrawableFilter.operation_get_details(name)
    info = {names[i]: values.index(i) for i in range(len(names))} if ok else {}
    return str(info.get("title") or name)


def same(t, want, got):
    if t == "color":
        return tuple(round(x, 4) for x in Gegl.Color.new(want).get_rgba()) == tuple(round(x, 4) for x in got.get_rgba())
    if t == "double":
        return abs(float(got) - want) < 1e-9
    return got == want


def try_on_copy(image, name, title, values, mode):
    """画像の複製に、同じ設定でかけて、設定を読み戻す。作ったコードは動かさない。"""
    dup = image.duplicate()
    try:
        if not dup.get_layers():
            raise ValueError("レイヤーがないので、試せません")
        layer = dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
        f = Gimp.DrawableFilter.new(layer, name, title)
        cfg = f.get_config()
        for k, t, v in values:
            cfg.set_property(k, Gegl.Color.new(v) if t == "color" else v)
        bad = [k for k, t, v in values if not same(t, v, cfg.get_property(k))]
        f.update()
        getattr(layer, filtercode.MODES[mode])(f)
        return bad
    finally:
        dup.delete()


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "フィルターの Python のコード",
                                   ["filter-name", "settings", "apply-mode", "try-run", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    name_out = ""
    try:
        name = filtercode.check_name(g("filter-name"), list(Gimp.DrawableFilter.operation_get_available()))
        descs = describe_pspecs(name)
        values = filtercode.build_values(descs, filtercode.parse_settings(g("settings")))
        title = title_of(name)
        src = filtercode.render(name, title, values, g("apply-mode"))
        problems = filtercode.verify(src, name, values)
        if problems:
            raise ValueError("作ったコードに問題があります：" + "／".join(problems))
        lines = [f"フィルター：{title}（{name}）。設定できるもの {len(descs)} 個"]
        lines += ["  " + filtercode.describe_prop(d) for d in descs[:MAX_LISTED]]
        if len(descs) > MAX_LISTED:
            lines.append(f"  ほか {len(descs) - MAX_LISTED} 個")
        lines.append("作ったコード：")
        lines += ["  " + l for l in src.splitlines()]
        if g("try-run"):
            bad = try_on_copy(image, name, title, values, g("apply-mode"))
            if bad:
                raise ValueError("試しにかけると、読み戻した設定が違いました：" + "・".join(bad))
            lines.append("画像の複製に試しにかけ、設定を読み戻すと、入れた値と同じでした（開いている画像は変えていません）")
        out_dir = gimp_io.gfile_to_path(g("output-folder"))
        if out_dir is not None:
            target = export.reserve_output(export.check_out_dir(out_dir), filtercode.code_name(name))
            try:
                target.write_text(src, encoding="utf-8")
            except Exception:
                export.release_output(target)
                raise
            name_out = target.name
            lines.append(f"{name_out} に書きました")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, src))
    rv.insert(3, GObject.Value(GObject.TYPE_STRING, name_out))
    return rv


class FilterCode(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PLUG_IN_PROC]

    def do_create_procedure(self, name):
        if name != PLUG_IN_PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, run, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE |
                                       Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.set_menu_label("フィルターの Python のコード...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("GEGL のフィルターの名前と設定から、Gimp.DrawableFilter のコードを作ります",
                                    "開いている画像は変えません。コードのファイルは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("filter-name", "フィルターの名前（gegl:…）", None, "gegl:gaussian-blur",
                                      GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("settings", "設定（名前=値 を「,」で区切る）", None, "std-dev-x=5, std-dev-y=5",
                                      GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        for i, k in enumerate(filtercode.MODES):
            mode.add(k, i, filtercode.MODE_NAMES[k], "")
        procedure.add_choice_argument("apply-mode", "かけかた", None, mode, "merge", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("try-run", "画像の複製で試す", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "コードを書くフォルダ（なければ書かない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("code", "作ったコード", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("file", "書いたファイルの名前", None, "", GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(FilterCode.__gtype__, sys.argv)
