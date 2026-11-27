#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-24：処理の履歴（いつ・何を・どの設定で）を記録する

すること
- 「記録する」：いまの画像の大きさ・解像度・レイヤーの名前と、書いたメモ・設定を、1 回 1 つの JSON に残す。
  前の記録と比べて、変わったところを出す。見えている状態の PNG（スナップショット）も残せる
- 「一覧を見る」：その画像の記録を、番号の順に並べる
- 「一覧を CSV に書き出す」：表計算ソフトで見られる CSV を、新しい名前で書く

セキュリティと決まり
- 画像は変えない。前の記録・CSV・スナップショットは上書きしない（排他的に作る。T05）
- 記録は JSON だけ。読むときは形を確かめ、NaN・2回書き・知らない項目・大きすぎるもの・リンクを断る（T03・T07）
- eval・exec・pickle は使わない。設定の「名前=値」も正規表現で読む
- スナップショットの場所は記録に書かず、番号から作る（記録を書きかえて、フォルダの外を開かせない）
- 画像のファイル名だけを書き、フォルダの場所は書かない。PNG にメタデータは入れない
- ネットにつながない。外部コマンドを呼ばない。AI は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, history

PLUG_IN_PROC = "plug-in-gpm-history"
PLUG_IN_BINARY = "gpm-history"


def image_name(image):
    src = gimp_io.source_path(image)
    return src.name if src is not None else "名前なし"


def record(image, folder, stem, note, settings, snap):
    seq = history.next_seq(folder, stem)
    recs, problems = history.read_records(folder, stem)
    prev = recs[-1] if recs else None
    _ok, _x, yres = image.get_resolution()
    rec = history.make_record(seq, history.now_text(), image_name(image), image.get_width(), image.get_height(),
                              yres, [l.get_name() for l, _ in gimp_io.walk_all_layers(image)],
                              note, settings, snap)
    made = []
    try:
        path = history.create_exclusive(folder, history.record_name(stem, seq))
        made.append(path)
        if snap:
            png = history.create_exclusive(folder, history.snapshot_name(stem, seq))
            made.append(png)
            dup = gimp_io.visible_copy(image, "png")        # メタデータなし。元の画像は変えない
            try:
                gimp_io.export_image(dup, png, "png")
            finally:
                dup.delete()
        history.write_record(path, rec)
    except Exception:
        history.cleanup(made)                              # この回で作ったファイルだけを消す
        raise
    lines = [f"処理の履歴：{path.name} に記録しました（番号 {seq}）。画像は変えていません",
             history.line(rec)] + ["前の記録から：" + t for t in history.diff(prev, rec)]
    if snap:
        lines.append(f"スナップショット：{history.snapshot_name(stem, seq)}")
    return lines + ["飛ばした記録：" + p for p in problems], path.name, seq


def listing(folder, stem):
    recs, problems = history.read_records(folder, stem)
    lines = [f"処理の履歴：{stem} の記録 {len(recs)} 件"] + [history.line(r) for r in recs]
    return lines + ["飛ばした記録：" + p for p in problems], "", len(recs)


def to_csv(folder, stem):
    recs, problems = history.read_records(folder, stem)
    if not recs:
        raise ValueError("読める記録がありません")
    path = export.reserve_output(folder, f"{stem}.history.csv")       # 同じ名前があれば (2) をつける
    try:
        history.write_csv(path, recs)
    except Exception:
        history.cleanup([path])
        raise
    lines = [f"処理の履歴：{len(recs)} 件を {path.name} に書き出しました",
             "表計算ソフトで式として動かないよう、= + - @ で始まるセルの先頭に ' をつけています"]
    return lines + ["飛ばした記録：" + p for p in problems], path.name, len(recs)


def run(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "処理の履歴",
                                   ["action", "folder", "note", "settings", "snapshot"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        action = g("action")
        if action not in ("record", "list", "csv"):
            raise ValueError("設定が正しくありません")
        folder = gimp_io.gfile_to_path(g("folder"))
        if folder is None:
            raise ValueError("履歴を置くフォルダを選んでください")
        folder = export.check_out_dir(folder)
        stem = history.stem_of(image_name(image))
        if action == "record":
            note = history._one_line("メモ", g("note") or "", history.MAX_NOTE)
            settings = history.parse_settings(g("settings") or "")
            lines, name, count = record(image, folder, stem, note, settings, g("snapshot"))
        elif action == "list":
            lines, name, count = listing(folder, stem)
        else:
            lines, name, count = to_csv(folder, stem)
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    lines.append(history.NOTE_SCOPE)
    Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(GObject.TYPE_STRING, name))
    rv.insert(3, GObject.Value(GObject.TYPE_INT, count))
    return rv


class History(Gimp.PlugIn):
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
        procedure.set_menu_label("処理の履歴（記録・一覧・CSV）...")
        procedure.add_menu_path("<Image>/File/GPM")
        procedure.set_documentation("いつ・何を・どの設定で処理したかを、1 回 1 つの JSON に記録します",
                                    "画像は変えません。前の記録は上書きしません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        action = Gimp.Choice.new()
        action.add("record", 0, "記録する", "")
        action.add("list", 1, "一覧を見る", "")
        action.add("csv", 2, "一覧を CSV に書き出す", "")
        procedure.add_choice_argument("action", "すること", None, action, "record", GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("folder", "履歴を置くフォルダ", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None, GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("note", "何をしたか（メモ。200 文字まで）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("settings", "設定（名前=値 を ; で区切る）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("snapshot", "見えている状態の PNG も残す（スナップショット）", None, False,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.add_string_return_value("file", "書いたファイルの名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_int_return_value("count", "番号か件数", None, 0, 10000, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(History.__gtype__, sys.argv)
