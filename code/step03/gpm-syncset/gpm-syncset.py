#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-35：設定を同期（Lightroom の「設定を同期」・Camera Raw の「現像設定をコピー／ペースト」の代わり）

すること
- 選んだレイヤー（手本）に残っている「あとから直せるフィルター」を読み、ほかの開いている画像の、選んであるレイヤーに写す
- 写すフィルターは番号で選べる（空なら全部）。写した先のフィルターの名前には「同期：」がつく
- 「置きかえる」：写す前に、前に同期で足したフィルター（「同期：」）だけを外す。自分でかけたフィルターは消さない

決まり
- AI ではない。ネットにつながない。ファイルは読まない・書かない
- 写すのは、あとから直せる形のまま（焼きこまない）。画像ごとに「元に戻す」1 回で戻せる
- 手本の画像には写さない。既定は「見るだけ」
- 写すのは、直前の「見るだけ」で出した一覧（フルパスと画像の ID）と、写すときの写す先が同じときだけ。
  見るだけの記録は GIMP の中（保存しない parasite）に置き、写したら消す。ファイルには書かない
- 内容をロックしたレイヤー（親のグループのロックもふくむ）と、大きすぎる画像には写さず、理由を出す
"""
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gegl

from gpm_core import action, gimp_io, safety, syncset

PROC = "plug-in-gpm-syncset"
PLUG_IN_BINARY = "gpm-syncset"
FIELDS = ["pick", "mode", "preview"]
RECORD = "gpm-syncset-preview"          # 見るだけの記録（GIMP の中だけ。保存しない）


def one_layer(image, drawables):
    if len(drawables) != 1 or not isinstance(drawables[0], Gimp.Layer) or drawables[0].is_group():
        raise ValueError("手本のレイヤーを 1 つだけ選んでください（グループは選べません）")
    if drawables[0].get_parent() is not None:
        raise ValueError("いちばん上の階層のレイヤーを選んでください（グループの中のレイヤーは、まだ扱いません）")
    return drawables[0]


def read_filter(f):
    op = f.get_operation_name()
    descs = gimp_io.filter_pspecs(op)
    cfg = f.get_config()
    read = {}
    for d in descs:
        v = cfg.get_property(d["name"])
        read[d["name"]] = tuple(v.get_rgba()) if d["type"] == "color" else v
    return action.record_step(op, f.get_name() or op, f.get_opacity(), descs, read)


def image_path(im):
    p = gimp_io.source_path(im)
    return str(p) if p else ""


def image_name(im):
    return syncset.label(image_path(im), im.get_id())


def locked(layer):
    """そのレイヤーか、親のグループが、内容をロックしているか。"""
    while layer is not None:
        if layer.get_lock_content():
            return True
        layer = layer.get_parent()
    return False


def saved_record():
    p = Gimp.get_parasite(RECORD)
    return bytes(v & 0xFF for v in p.get_data()).decode("utf-8", "replace") if p else None


def save_record(text):
    data = [v - 256 if v > 127 else v for v in text.encode("utf-8")]          # GIMP は符号つきの 1 バイトで受け取る
    Gimp.attach_parasite(Gimp.Parasite.new(RECORD, 0, data))                  # 0：保存しない（GIMP を閉じれば消える）


def drop_record():
    if Gimp.get_parasite(RECORD):
        Gimp.detach_parasite(RECORD)


def source_steps(layer):
    steps, notes = [], []
    for f in action.play_order(layer.get_filters()):
        if not f.get_visible():
            notes.append(f"「{safety.clean_text(f.get_name())[:40]}」は隠してあるので、写しません")
            continue
        if f.get_blend_mode() != Gimp.LayerMode.REPLACE:
            notes.append(f"「{safety.clean_text(f.get_name())[:40]}」はかけかた（モード）を変えてあるので、写しません")
            continue
        step, skipped = read_filter(f)
        if skipped:
            notes.append(f"「{step['title']}」の {'・'.join(skipped)} は写せない型なので、写した先では最初の値のままです")
        steps.append(step)
    return steps, notes


def sync(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "設定をほかの画像に同期", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        layer = one_layer(image, drawables)
        mode = syncset.check_mode(g("mode"))
        steps, notes = source_steps(layer)
        pick = syncset.parse_pick(g("pick"), len(steps))
        chosen = [dict(steps[i], title=syncset.synced_title(steps[i]["title"])) for i in pick]
        plan = action.plan({"steps": chosen}, list(Gimp.DrawableFilter.operation_get_available()), gimp_io.filter_pspecs)
        infos, by_id = [], {}
        for im in Gimp.get_images():
            sel = list(im.get_selected_layers())
            infos.append({"id": im.get_id(), "name": image_name(im), "path": image_path(im),
                          "size": (im.get_width(), im.get_height()),
                          "layer_id": sel[0].get_id() if len(sel) == 1 else 0,
                          "layers": [{"name": safety.clean_text(l.get_name())[:40], "group": l.is_group(),
                                      "nested": l.get_parent() is not None, "locked": locked(l)} for l in sel]})
            by_id[im.get_id()] = (im, sel)
        targets, skipped = syncset.choose_targets(infos, image.get_id())
        lines = [f"手本：「{image_name(image)}」の「{safety.clean_text(layer.get_name())[:40]}」"]
        lines += [f"  {n}. {s['title']}（{s['op']}）" for n, s in enumerate(steps, 1)]
        lines.append(f"写すもの：{'・'.join(str(i + 1) for i in pick)} 番（{len(pick)} 個）、かけかた：{'前の同期を置きかえる' if mode == 'replace' else '足す'}")
        if not targets:
            raise ValueError("写す先の画像がありません。写したい画像を開いて、レイヤーを 1 つ選んでおいてください" +
                             ("。" + "。".join(skipped) if skipped else ""))
        record = syncset.preview_record(image.get_id(), layer.get_id(), pick, mode, [f"{s['title']} {s['op']} {s.get('opacity')} {s.get('values')!r}" for s in chosen], targets)
        if g("preview"):
            save_record(record)
            lines.insert(0, "まだ写していません（「見るだけ」をオフにすると、この一覧の画像だけに写します。一覧が変われば写しません）")
            lines += [f"写す先：「{t['name']}」" for t in targets]
        else:
            diff = syncset.preview_mismatch(saved_record(), record)
            if diff:
                raise ValueError("写しませんでした。" + "。".join(diff) + "。「見るだけ」からやり直してください")
            done = []
            for t in targets:
                im, sel = by_id[t["id"]]
                dst = sel[0]
                im.undo_group_start()
                try:
                    gone = 0
                    if mode == "replace":
                        for f in list(dst.get_filters()):
                            if syncset.is_synced(f.get_name()):
                                f.delete()
                                gone += 1
                    gimp_io.apply_filter_steps(dst, plan, "append")      # あとから直せる形のまま足す
                except Exception as e:
                    drop_record()
                    so_far = "・".join(done) if done else "なし"
                    raise ValueError(f"「{t['name']}」で止めました（{gimp_io.short_error(e)}）。ここまでに写した画像：{so_far}。"
                                     "写した画像は、画像ごとに「元に戻す」で戻せます") from e
                finally:
                    im.undo_group_end()
                done.append(f"「{t['name']}」")
                extra = f"（前の同期 {gone} 個を外した）" if mode == "replace" else ""
                lines.append(f"写した：「{t['name']}」の「{safety.clean_text(dst.get_name())[:40]}」に {len(plan)} 個{extra}")
            drop_record()                                       # 写したら、見るだけの記録は消す（次はまた見るだけから）
            lines.insert(0, f"{len(targets)} 枚の画像に写しました（手本の画像は変えていません。保存はしていません）")
        lines += notes + skipped
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class SyncSet(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, sync, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE)
        procedure.set_menu_label("設定をほかの画像に同期...")
        procedure.add_menu_path("<Image>/Image/GPM")              # ほかの画像を変えるツールは「画像」
        procedure.set_documentation("選んだレイヤーのフィルター（あとから直せる形）を、ほかの開いている画像に写します",
                                    "焼きこみません。既定は見るだけです。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("pick", "写すフィルターの番号（「1,3」「2-3」。空なら全部）", None, "",
                                      GObject.ParamFlags.READWRITE)
        mode = Gimp.Choice.new()
        mode.add("add", 0, "足す", "")
        mode.add("replace", 1, "前の同期を置きかえる（「同期：」だけを外す）", "")
        procedure.add_choice_argument("mode", "かけかた", None, mode, "replace", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "写さずに、一覧だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(SyncSet.__gtype__, sys.argv)
