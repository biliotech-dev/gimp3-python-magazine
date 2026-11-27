#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-18：レイヤーパネルの整理（空のレイヤーを消す・自動の名前を中身からつけ直す）

すること
- 空のレイヤーを見つける（透明な画素だけのレイヤー、文字が空の文字レイヤー、中身のないグループ）
- GIMP が自動でつけた名前（「レイヤー」「〜のコピー」「〜 #1」など）だけを、中身から名前をつけ直す（グループの名前は変えない）
  （文字のレイヤーは文字から、1色だけなら色から、それ以外は大きさから）
- 「一覧だけ」（最初の値）・「コピーを整理」・「この画像を整理」から選ぶ

セキュリティと決まり
- 最初の値は「一覧だけ」。何も変えない
- 「この画像を整理」は、元に戻す（undo）の1回分にまとめる（画面で戻せるかは未検証）
- 人がつけた名前は変えない。「背景」も変えない
- 鍵（ロック）がかかったレイヤーは、消さず、名前も変えない
- 最後の1枚は消さない
- 調べるときは複製した画像を使う（選択範囲があっても結果が変わらないように。開いている画像の選択範囲も変えない）
- 名前に入れる文字から、制御文字や見えない書式文字を取り除き、40文字までにする
- 2000枚まで。一覧（CSV）は式として動かないようにする。保存先の直下に、上書きせずに書く（T03・T04・T05）
- ネットにつながない。外部コマンドを呼ばない。eval・pickle を使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import export, gimp_io, layers, text
from gpm_core.report import write_report

PLUG_IN_PROC = "plug-in-gpm-layer-tidy"
PLUG_IN_BINARY = "gpm-layer-tidy"
REPORT_NAME = "gpm-layer-tidy-report.csv"
UNIFORM_STD = 0.01        # 色のばらつきがこれより小さければ「1色だけ」


def is_locked(layer) -> bool:
    return layer.get_lock_content() or layer.get_lock_position() or layer.get_lock_visibility()


def layer_text(layer) -> str:
    t = layer.get_text()
    if t is None:                              # 書式つきの文字は markup に入っている
        m = layer.get_markup()
        t = text.strip_markup(m) if m else ""
    return t


def is_empty_pixels(layer) -> bool:
    """透明な画素だけなら True。透明度のヒストグラムの平均が 0（1画素でも色があれば 0 より大きい）。"""
    if not layer.has_alpha():
        return False
    ok, mean, *_ = layer.histogram(Gimp.HistogramChannel.ALPHA, 0.0, 1.0)
    return ok and mean == 0.0


def content_name(layer) -> str:
    if layer.is_text_layer():
        return layers.text_name(layer_text(layer))
    rgb = []
    for ch in (Gimp.HistogramChannel.RED, Gimp.HistogramChannel.GREEN, Gimp.HistogramChannel.BLUE):
        ok, mean, std, *_ = layer.histogram(ch, 0.0, 1.0)
        if not ok or std >= UNIFORM_STD:
            return layers.picture_name(layer.get_width(), layer.get_height())
        rgb.append(int(round(mean)))
    return layers.fill_name(*rgb)


def plan(work):
    """複製した画像 work を調べて、[(場所, いまの名前, すること, 新しい名前, 理由)] を、上から順に返す。

    場所は、上からの番号の並び（グループの中は 0.1 のように）。消すものは、グループの中から先に決める。
    """
    rows = []
    count = [0]

    def visit(items, prefix):
        alive = 0
        for i, layer in enumerate(items):
            count[0] += 1
            if count[0] > layers.MAX_LAYERS:
                raise ValueError(f"レイヤーは {layers.MAX_LAYERS} 枚までです")
            where = f"{prefix}{i}"
            name = layer.get_name()
            if layer.is_group():
                start = len(rows)
                rows.append(None)                       # グループの行は、中を見てから決める
                kids = visit(layer.get_children(), where + ".")
                empty, why = kids == 0, "中身のないグループ"
            elif layer.is_text_layer():
                start = len(rows)
                rows.append(None)
                empty, why = layers.text_name(layer_text(layer)) == "", "文字が空"
            else:
                start = len(rows)
                rows.append(None)
                empty, why = is_empty_pixels(layer), "透明な画素だけ"
            if is_locked(layer):
                rows[start] = (where, name, "そのまま", "", "鍵がかかっている")
                alive += 1
            elif empty:
                rows[start] = (where, name, "消す", "", why)
            elif layers.is_auto_name(name) and not layer.is_group():
                new = content_name(layer)
                rows[start] = (where, name, "名前を変える", new, "自動でついた名前")
                alive += 1
            else:
                rows[start] = (where, name, "そのまま", "", "")
                alive += 1
        return alive

    alive = visit(work.get_layers(), "")
    if alive == 0:                                      # 最後の1枚は残す
        for i in range(len(rows) - 1, -1, -1):
            if rows[i][2] == "消す" and "." not in rows[i][0]:
                rows[i] = rows[i][:2] + ("そのまま", "", "最後の1枚なので残した")
                break
    return rows


def find(img, where):
    items = img.get_layers()
    layer = None
    for part in where.split("."):
        layer = items[int(part)]
        items = layer.get_children() if layer.is_group() else []
    return layer


def apply_plan(img, rows, remove_empty, rename):
    """img に rows を当てはめる。消すのは下から（番号がずれないように）。"""
    targets = [(find(img, r[0]), r) for r in rows]      # 先に全部見つけておく
    done = 0
    for layer, r in targets:
        if r[2] == "名前を変える" and rename:
            layer.set_name(r[3])
            done += 1
    for layer, r in reversed(targets):
        if r[2] == "消す" and remove_empty:
            img.remove_layer(layer)
            done += 1
    return done


def tidy(image, mode, remove_empty, rename, out_dir):
    gimp_io.check_image_size(image.get_width(), image.get_height())
    work = image.duplicate()
    try:
        Gimp.Selection.none(work)                       # 複製の選択範囲だけを外す
        rows = plan(work)
        if not remove_empty:
            rows = [r if r[2] != "消す" else r[:2] + ("そのまま", "", r[4] + "（消さない設定）") for r in rows]
        if not rename:
            rows = [r if r[2] != "名前を変える" else r[:2] + ("そのまま", "", "（名前を変えない設定）") for r in rows]
        result = image
        if mode == "copy":
            apply_plan(work, rows, remove_empty, rename)
            result, work = work, None
        elif mode == "apply":
            image.undo_group_start()
            try:
                apply_plan(image, rows, remove_empty, rename)
            finally:
                image.undo_group_end()
    finally:
        if work is not None:
            work.delete()
    report = None
    if out_dir is not None:
        folder = export.check_out_dir(out_dir)
        report = export.reserve_output(folder, REPORT_NAME)
        write_report(report, ["場所", "いまの名前", "すること", "新しい名前", "理由"], rows)
    return result, rows, report


def run(procedure, run_mode, image, drawables, config, data):
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤーパネルの整理",
                                   ["mode", "remove-empty", "rename", "output-folder"], PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    mode = config.get_property("mode")
    try:
        result, rows, report = tidy(image, mode, config.get_property("remove-empty"),
                                    config.get_property("rename"),
                                    gimp_io.gfile_to_path(config.get_property("output-folder")))
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR,
                                           GLib.Error(gimp_io.short_error(e)))
    n_del = sum(1 for r in rows if r[2] == "消す")
    n_ren = sum(1 for r in rows if r[2] == "名前を変える")
    head = {"report": "一覧だけ（何も変えていません）", "copy": "コピーを整理しました",
            "apply": "この画像を整理しました（元に戻すの1回分にまとめています）"}[mode]
    if mode == "copy" and run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.Display.new(result)
    Gimp.message(f"{head}：消す {n_del} 枚／名前を変える {n_ren} 枚"
                 + (f"。結果の一覧：{report.name}" if report else ""))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(Gimp.Image, result))
    return rv


class LayerTidy(Gimp.PlugIn):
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
        procedure.set_menu_label("レイヤーパネルの整理...")
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation("空のレイヤーを消し、自動でついた名前を中身からつけ直します",
                                    "最初は一覧だけを作り、何も変えません。人がつけた名前と、鍵のかかったレイヤーは変えません。",
                                    None)
        procedure.set_attribution("GPM", "GPM", "2026")
        mode = Gimp.Choice.new()
        mode.add("report", 0, "一覧だけ（何も変えない）", "")
        mode.add("copy", 1, "コピーを整理（新しい画像）", "")
        mode.add("apply", 2, "この画像を整理（元に戻すの1回分にまとめる）", "")
        procedure.add_choice_argument("mode", "どうするか", None, mode, "report", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("remove-empty", "空のレイヤーを消す", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("rename", "自動でついた名前を、中身からつけ直す", None, True,
                                       GObject.ParamFlags.READWRITE)
        procedure.add_file_argument("output-folder", "一覧（CSV）の保存先（空なら書かない）", None,
                                    Gimp.FileChooserAction.SELECT_FOLDER, True, None,
                                    GObject.ParamFlags.READWRITE)
        procedure.add_image_return_value("image", "整理した画像（一覧だけのときは、元の画像）", None, False,
                                         GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(LayerTidy.__gtype__, sys.argv)
