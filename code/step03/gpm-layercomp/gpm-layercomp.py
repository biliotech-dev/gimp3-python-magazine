#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-16：レイヤーカンプ（Photoshop のレイヤーカンプの代わり）

すること
- いまのレイヤーの 表示・位置・不透明度 を、名前をつけて覚える（カンプ）
- 覚えたカンプに、1 回で切りかえる（1 回の「元に戻す」で戻せる）
- カンプを 1 つずつ書き出す。開いている画像は変えない（複製で作業して、すぐ消す）

決まり
- AI ではない。外部ライブラリ・ネット・外部コマンドは使わない
- カンプは画像のパラサイトに JSON で入れる（XCF に保存される）。読むときは全部を確かめる。eval・pickle は使わない
- レイヤーはタトゥー（開き直しても変わらない番号）で見分ける。複製ではタトゥーが変わるので、上からの順番で探す
- 書き出しは上書きしない。ファイルの名前はカンプの名前から作るが、フォルダの区切りと「..」は使わない
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject

from gpm_core import artboard, export, gimp_io, layercomp

SAVE_PROC = "plug-in-gpm-layercomp-save"
APPLY_PROC = "plug-in-gpm-layercomp-apply"
DELETE_PROC = "plug-in-gpm-layercomp-delete"
EXPORT_PROC = "plug-in-gpm-layercomp-export"
PLUG_IN_BINARY = "gpm-layercomp"
FORMATS = {"png": "PNG", "jpeg": "JPEG"}


def read_comps(image):
    p = image.get_parasite(layercomp.PARASITE)
    if p is None:
        return layercomp.empty()
    layercomp.check_size(p.size)                                         # 中身をバイトに直す前に、大きさを見る
    return layercomp.load_bytes(bytes(v & 0xFF for v in p.get_data()))     # 符号つきの数で返ることがある


def write_comps(image, data):
    raw = layercomp.dump_bytes(data)
    signed = [b - 256 if b > 127 else b for b in raw]          # GIMP 3.2.8 のパラサイトは -128〜127 の数で渡す
    image.attach_parasite(Gimp.Parasite.new(layercomp.PARASITE, Gimp.PARASITE_PERSISTENT | Gimp.PARASITE_UNDOABLE, signed))


def state_of(layer):
    _ok, x, y = layer.get_offsets()
    return {"name": layer.get_name(), "visible": bool(layer.get_visible()), "x": x, "y": y,
            "opacity": round(float(layer.get_opacity()), 3)}


def current(image):
    """タトゥー → (レイヤー, 状態)。上からの順番も返す。"""
    walk = [layer for layer, _shown in gimp_io.walk_all_layers(image)]
    if len(walk) > layercomp.MAX_LAYERS:
        raise layercomp.CompError(f"レイヤーが {len(walk)} 枚あります。{layercomp.MAX_LAYERS} 枚までです")
    return walk, {layer.get_tattoo(): (layer, state_of(layer)) for layer in walk}


def apply_to(layers_by_tattoo, comp):
    """layers_by_tattoo：元の画像のタトゥー → 変えるレイヤー（複製のレイヤーでもよい）。"""
    now = {}
    for t, layer in layers_by_tattoo.items():
        st = state_of(layer)
        if layer.is_group():                                  # グループの位置は、中のレイヤーで決まる
            want = comp["layers"].get(str(t))
            if want:
                st["x"], st["y"] = want["x"], want["y"]
        now[t] = st
    changes, missing, untouched = layercomp.plan(comp, now)
    for t, diff in changes:
        layer = layers_by_tattoo[t]
        if "visible" in diff:
            layer.set_visible(diff["visible"])
        if "opacity" in diff:
            layer.set_opacity(diff["opacity"])
        if "x" in diff or "y" in diff:
            st = now[t]
            layer.set_offsets(diff.get("x", st["x"]), diff.get("y", st["y"]))
    # かけたあとに読み直す（ロックしたレイヤーは、エラーを出さずに変わらないことがある）
    after = {t: state_of(layers_by_tattoo[t]) for t, _diff in changes}
    real, stuck = layercomp.verify(changes, now, after)
    return real, stuck, missing, untouched


def result(procedure, lines, count=None):
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    if count is not None:
        rv.insert(2, GObject.Value(GObject.TYPE_INT, count))
    return rv


def fail(procedure, e):
    return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))


def ask(procedure, run_mode, config, title, fields):
    if run_mode != Gimp.RunMode.INTERACTIVE:
        return True
    return gimp_io.show_dialog(procedure, config, title, fields, PLUG_IN_BINARY)


def run_save(procedure, run_mode, image, drawables, config, data):
    if not ask(procedure, run_mode, config, "レイヤーカンプを覚える", ["comp-name"]):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        comps = read_comps(image)
        _walk, cur = current(image)
        new, replaced = layercomp.put(comps, config.get_property("comp-name"), {t: s for t, (_l, s) in cur.items()})
        write_comps(image, new)
        comp = new["comps"][-1]
        lines = [f"カンプ「{comp['name']}」を{'入れかえました' if replaced else '覚えました'}：{layercomp.describe(comp)}",
                 f"この画像のカンプ：{'・'.join(c['name'] for c in new['comps'])}（XCF に保存すると、一緒に残ります）"]
    except Exception as e:
        return fail(procedure, e)
    return result(procedure, lines)


def run_apply(procedure, run_mode, image, drawables, config, data):
    if not ask(procedure, run_mode, config, "レイヤーカンプに切りかえる", ["comp-name"]):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        comp = layercomp.find(read_comps(image), config.get_property("comp-name"))
        _walk, cur = current(image)
        image.undo_group_start()
        try:
            real, stuck, missing, untouched = apply_to({t: l for t, (l, _s) in cur.items()}, comp)
        finally:
            image.undo_group_end()
        lines = [f"カンプ「{comp['name']}」に切りかえました（変えたレイヤー {len(real)} 枚）"]
        if stuck:
            lines.append(f"  変えられなかったレイヤー：{layercomp.names(stuck)}（ロックを外してから、もう一度切りかえてください）")
        if missing:
            lines.append(f"  見つからないレイヤー：{layercomp.names(missing)}（消したか、別の画像から来たカンプです）")
        if untouched:
            lines.append(f"  カンプのあとで足したレイヤー {untouched} 枚は、そのままにしました")
    except Exception as e:
        return fail(procedure, e)
    return result(procedure, lines)


def run_delete(procedure, run_mode, image, drawables, config, data):
    if not ask(procedure, run_mode, config, "レイヤーカンプを消す", ["comp-name"]):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        comps = read_comps(image)
        comp = layercomp.find(comps, config.get_property("comp-name"))
        comps["comps"] = [c for c in comps["comps"] if c["name"] != comp["name"]]
        write_comps(image, comps)
        lines = [f"カンプ「{comp['name']}」を消しました（のこり {len(comps['comps'])} 個）"]
    except Exception as e:
        return fail(procedure, e)
    return result(procedure, lines)


def run_export(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if not ask(procedure, run_mode, config, "レイヤーカンプを書き出す", ["output-folder", "format"]):
        return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    made = []
    try:
        dst = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
        comps = read_comps(image)["comps"]
        if not comps:
            raise layercomp.CompError("この画像には、カンプがありません。先に「レイヤーカンプを覚える...」を使ってください")
        walk, _cur = current(image)
        tattoos = [layer.get_tattoo() for layer in walk]
        fmt = g("format")
        lines = [f"カンプ {len(comps)} 個を書き出します"]
        for i, comp in enumerate(comps):
            gimp_io.progress(i, len(comps), comp["name"])
            target = export.reserve_output(dst, artboard.file_stem(comp["name"]) + export.FORMAT_EXT[fmt])
            dup = image.duplicate()
            try:
                dup_walk = [layer for layer, _shown in gimp_io.walk_all_layers(dup)]
                by_tattoo = dict(zip(tattoos, dup_walk))       # 複製はタトゥーが変わるので、上からの順番で対応させる
                _real, stuck, missing, _untouched = apply_to(by_tattoo, comp)
                if fmt == "jpeg":
                    gimp_io.flatten_onto(dup, "#FFFFFF")
                else:
                    gimp_io.merge_layers(dup)
                gimp_io.export_image(dup, target, fmt)
            except Exception:
                export.release_output(target)
                raise
            finally:
                dup.delete()
            made.append(target.name)
            note = f"（見つからないレイヤー {len(missing)} 枚）" if missing else ""
            mark = "△" if stuck else "○"
            lines.append(f"  {mark} {layercomp.describe(comp)} → {target.name}{note}")
            if stuck:
                lines.append(f"      カンプのとおりにならなかったレイヤー：{layercomp.names(stuck)}（ロックを外してください）")
        lines.append(f"書き出し {len(made)} 枚。開いている画像は変えていません")
    except Exception as e:
        return fail(procedure, e)
    Gimp.message("\n".join(lines))
    return result(procedure, lines, len(made))


class LayerComp(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [SAVE_PROC, APPLY_PROC, DELETE_PROC, EXPORT_PROC]

    def do_create_procedure(self, name):
        table = {
            SAVE_PROC: (run_save, "レイヤーカンプを覚える...", "いまのレイヤーの表示・位置・不透明度を、名前をつけて覚えます"),
            APPLY_PROC: (run_apply, "レイヤーカンプに切りかえる...", "覚えたカンプの表示・位置・不透明度に、1 回で切りかえます"),
            DELETE_PROC: (run_delete, "レイヤーカンプを消す...", "覚えたカンプを 1 つ消します"),
            EXPORT_PROC: (run_export, "レイヤーカンプを書き出す...", "覚えたカンプを 1 つずつ書き出します。開いている画像は変えません"),
        }
        if name not in table:
            return None
        fn, label, doc = table[name]
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, fn, None)
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_image_types("*")
        procedure.set_menu_label(label)
        procedure.add_menu_path("<Image>/Layer/GPM")
        procedure.set_documentation(doc, "カンプは画像のパラサイトに入り、XCF に保存されます。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        if name == EXPORT_PROC:
            procedure.add_file_argument("output-folder", "書き出すフォルダ", None,
                                        Gimp.FileChooserAction.SELECT_FOLDER, False, None, GObject.ParamFlags.READWRITE)
            fmt = Gimp.Choice.new()
            for i, (k, lab) in enumerate(FORMATS.items()):
                fmt.add(k, i, lab, "")
            procedure.add_choice_argument("format", "書き出す形式", None, fmt, "png", GObject.ParamFlags.READWRITE)
        else:
            procedure.add_string_argument("comp-name", "カンプの名前", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        if name == EXPORT_PROC:
            procedure.add_int_return_value("count", "書き出した枚数", None, 0, 100000, 0, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(LayerComp.__gtype__, sys.argv)
