#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-25：目標の容量（KB）に収めて書き出す

すること
- 見えている状態を、JPEG か WebP で、目標の容量以下になる、いちばん高い品質で書き出す
- 品質は二分探索で探す（書き出して大きさを測る。12 回まで）
- 下限の品質でも収まらなければ、書き出さずに、縮める幅の目安を出す
- 最初は試し運転（探すだけで、保存先には書かない）

セキュリティと決まり
- 元の画像は変えない。複製から書き出す。メタデータは入れない
- 試しの書き出しは、自分だけが読める一時フォルダ（tempfile）に置き、終わったら消す
- 保存先は、選んだフォルダの直下に、同じ名前があれば「 (2)」をつけて書く（上書きしない。T05）
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, kbfit

PLUG_IN_PROC = "plug-in-gpm-kbfit"
PLUG_IN_BINARY = "gpm-kbfit"


def fit(copy, fmt, limit, q_min, work):
    def size_of(q):
        p = work / f"q{q:03d}{'.jpg' if fmt == 'jpeg' else '.webp'}"
        gimp_io.export_image(copy, p, fmt, q)
        return p.stat().st_size
    q, tried = kbfit.search(size_of, limit, q_min)
    return q, tried, (work / f"q{q:03d}{'.jpg' if fmt == 'jpeg' else '.webp'}") if q else None


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "目標の容量に収めて書き出す",
                                   ["format", "target-kb", "kb-unit", "min-quality", "output-folder", "dry-run"],
                                   PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    copy = None
    name, best_q, best_size = "", 0, 0
    try:
        fmt, unit = g("format"), g("kb-unit")
        if fmt not in kbfit.FORMATS:
            raise ValueError("形式は JPEG か WebP です")
        limit = kbfit.target_bytes(g("target-kb"), unit)
        q_min = kbfit.check_min_quality(g("min-quality"))
        out_dir = None
        if not g("dry-run"):
            out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        copy = gimp_io.visible_copy(image, fmt)            # メタデータなし。元の画像は変えない
        with tempfile.TemporaryDirectory(prefix="gpm-kbfit-") as tmp:
            q, tried, path = fit(copy, fmt, limit, q_min, Path(tmp))
            tried_txt = "・".join(f"{a}→{b:,}" for a, b in sorted(tried))
            if q is None:
                at_min = dict(tried)[q_min]
                w = kbfit.suggest_width(image.get_width(), at_min, limit)
                lines = [f"目標の容量に収まりませんでした。下限の品質 {q_min} でも {kbfit.kb_text(at_min)}。何も書いていません",
                         f"試した品質とバイト：{tried_txt}",
                         f"幅を {w}px くらいに縮めると、収まる見こみです（目安）。縮めた複製でもう一度試してください"]
            else:
                best_q, best_size = q, path.stat().st_size
                lines = ["目標の容量に収めて書き出す：" + kbfit.describe(fmt, q, best_size, limit, unit, len(tried)),
                         f"試した品質とバイト：{tried_txt}"]
                if out_dir is None:
                    lines.append("試し運転です。保存先には書いていません")
                else:
                    src = gimp_io.source_path(image)
                    stem = src.stem if src is not None else "image"
                    target = export.reserve_output(out_dir, kbfit.output_name(stem, fmt, g("target-kb")))
                    try:
                        shutil.copyfile(path, target)
                    except Exception:
                        export.release_output(target)
                        raise
                    name = target.name
                    lines.append(f"{name} に書き出しました（メタデータなし）")
        lines += [kbfit.NOTE_UNIT, kbfit.NOTE_LOOK]
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        if copy is not None:
            copy.delete()
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, name))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, best_q))
    rv.insert(4, GObject.Value(GObject.TYPE_INT, best_size))
    return rv


class KbFit(Gimp.PlugIn):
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
        procedure.set_menu_label("目標の容量に収めて書き出す（JPEG・WebP）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("目標の容量（KB）以下になる、いちばん高い品質を探して書き出します",
                                    "元の画像は変えません。同じ名前のファイルは上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        fmt = Gimp.Choice.new()
        fmt.add("jpeg", 0, "JPEG", "")
        fmt.add("webp", 1, "WebP", "")
        procedure.add_choice_argument("format", "形式", None, fmt, "jpeg", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("target-kb", "目標の容量（KB）", None, kbfit.MIN_KB, kbfit.MAX_KB, 200,
                                   GObject.ParamFlags.READWRITE)
        unit = Gimp.Choice.new()
        unit.add("1000", 0, "1KB＝1000 バイト（きびしいほう）", "")
        unit.add("1024", 1, "1KB＝1024 バイト", "")
        procedure.add_choice_argument("kb-unit", "KB の数え方", None, unit, "1000", GObject.ParamFlags.READWRITE)
        procedure.add_int_argument("min-quality", "下限の品質", None, kbfit.Q_LOW, kbfit.Q_HIGH, 50,
                                   GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("dry-run", "試し運転（探すだけ。保存先には書かない）", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("file", "書き出したファイルの名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("quality", "選んだ品質", None, 0, 100, 0, GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("bytes", "容量（バイト）", None, 0, 2 ** 31 - 1, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(KbFit.__gtype__, sys.argv)
