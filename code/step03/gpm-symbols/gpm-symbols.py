#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-37：シンボル（Affinity のシンボル・Figma のコンポーネントの代わり。GIMP 3.2 のリンクレイヤーを部品にする）

すること
- 開いている画像のリンクレイヤーを、部品（リンク先のファイル）ごとに一覧にする（どの画像の、どのレイヤーで使っているか）
- 番号で選んだ部品を、同じフォルダにある別の部品へ、まとめて差し替える。置きかたは fit・center・corner

決まり
- AI ではない。ネットにつながない。ほかのプログラムは動かさない。一時ファイルは作らない
- ファイルは書かない。部品のファイルは読むだけ（形と大きさとハッシュを確かめる）。画像は保存しない
- 新しい部品は、いまの部品と同じフォルダの中の名前だけ。PNG・JPEG・WebP だけ（ファイルの頭で確かめる）
- 内容をロックしたリンクレイヤー（親のグループもふくむ）と、ラスタライズしたリンクレイヤーは差し替えない
- 既定は「見るだけ」。差し替えるのは、直前の「見るだけ」の一覧（部品・新しい部品の中身・差し替える先）と同じときだけ。
  見るだけの記録は GIMP の中（保存しない parasite）に置き、差し替えたら消す
"""
import hashlib
import sys

import gi
gi.require_version('Gimp', '3.0')
gi.require_version('Gegl', '0.4')
from gi.repository import Gimp, GLib, GObject, Gio, Gegl

from gpm_core import collage, gimp_io, safety, symbols

PROC = "plug-in-gpm-symbols"
PLUG_IN_BINARY = "gpm-symbols"
FIELDS = ["part", "new_file", "place", "preview"]
RECORD = "gpm-symbols-preview"          # 見るだけの記録（GIMP の中だけ。保存しない）
PLACE_TEXT = {"fit": "前と同じ枠に収める", "center": "中心をそろえる", "corner": "左上をそろえる"}


def image_path(im):
    p = gimp_io.source_path(im)
    return str(p) if p else ""


def locked(layer):
    """そのレイヤーか、親のグループが、内容をロックしているか。"""
    while layer is not None:
        if layer.get_lock_content():
            return True
        layer = layer.get_parent()
    return False


def walk(layers):
    for l in layers:
        yield l
        if l.is_group():
            yield from walk(l.get_children())


def links():
    out, by_id = [], {}
    for im in Gimp.get_images():
        for l in walk(im.get_layers()):
            if not l.is_link_layer():
                continue
            f = l.get_file()
            out.append({"file": f.get_path() if f and f.get_path() else "", "image_id": im.get_id(),
                        "image_path": image_path(im), "layer_id": l.get_id(),
                        "layer": safety.clean_text(l.get_name())[:40], "locked": locked(l), "rasterized": l.is_rasterized()})
            by_id[l.get_id()] = l
    return out, by_id


def saved_record():
    p = Gimp.get_parasite(RECORD)
    return bytes(v & 0xFF for v in p.get_data()).decode("utf-8", "replace") if p else None


def save_record(text):
    data = [v - 256 if v > 127 else v for v in text.encode("utf-8")]          # GIMP は符号つきの 1 バイトで受け取る
    Gimp.attach_parasite(Gimp.Parasite.new(RECORD, 0, data))                  # 0：保存しない（GIMP を閉じれば消える）


def drop_record():
    if Gimp.get_parasite(RECORD):
        Gimp.detach_parasite(RECORD)


def where(u):
    return f"{symbols.label(u['image_path'], u['image_id'])}の「{u['layer']}」"


def rows(drawable):
    """中身をくらべるために、上から下まで同じ間をあけた数行を読む（R'G'B'A u8）。"""
    w, h = drawable.get_width(), drawable.get_height()
    buf = drawable.get_buffer()
    return b"".join(bytes(buf.get(Gegl.Rectangle.new(0, y, w, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
                    for y in symbols.sample_rows(h))


def layer_digest(drawable):
    """レイヤーの画素全部の SHA-256（R'G'B'A u8）。大きいレイヤーでも 256 行ずつ読む。"""
    w, h = drawable.get_width(), drawable.get_height()
    buf = drawable.get_buffer()
    hs = hashlib.sha256()
    for y in range(0, h, 256):
        hs.update(bytes(buf.get(Gegl.Rectangle.new(0, y, w, min(256, h - y)), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)))
    return hs.hexdigest()


def test_load(path, w, h):
    """リンクする前に、GIMP で一度ためしに開いてみる（あとで消す、見えない画像）。読めないか、大きさが頭とちがえば断る。
    あとで差し替えたレイヤーとくらべるために、数行の中身を返す。"""
    try:
        im = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(path)))
    except Exception as e:
        raise ValueError(f"GIMP で新しい部品を開けませんでした（{gimp_io.short_error(e)}）") from None
    if im is None:
        raise ValueError("GIMP で新しい部品を開けませんでした")
    try:
        if (im.get_width(), im.get_height()) != (w, h):
            raise ValueError(f"GIMP で開いた大きさ {im.get_width()}×{im.get_height()} が、ファイルの頭の {w}×{h} と合いません")
        layers = im.get_layers()
        if len(layers) != 1 or (layers[0].get_width(), layers[0].get_height()) != (w, h):
            raise ValueError(f"GIMP で開くとレイヤーが {len(layers)} 枚になります（動く画像などは使えません）")
        return rows(layers[0])
    finally:
        im.delete()


def put(l, x, y, w, h):
    """レイヤーを、ちょうど w×h にして x,y に置く。
    いまの位置のまま scale すると、画像の左上を中心に縮めるので、1 画素ずれることがある。先に 0,0 へ動かしてから縮める。"""
    l.set_offsets(0, 0)
    if (l.get_width(), l.get_height()) != (w, h):
        l.scale(w, h, False)
    l.set_offsets(x, y)


def link_rows(gfile):
    """もとの部品を、見えない画像にリンクレイヤーとして置いて、縮める前の数行を読む（もどしたあとにくらべる手本）。"""
    tmp = Gimp.Image.new(1, 1, Gimp.ImageBaseType.RGB)
    try:
        l = Gimp.LinkLayer.new(tmp, gfile)
        tmp.insert_layer(l, None, 0)
        return rows(l)
    finally:
        tmp.delete()


class Stopped(ValueError):
    """差し替えのとちゅうで止めた。もどしの結果まで、切らずに出す。"""


def restore(saved, ref):
    """差し替えた順の逆に、もとのファイル・大きさ・位置にもどし、そのあと本当に前と同じかを確かめる。
    中身は 2 つくらべる。もとのファイルにもどした直後（縮める前）の数行を手本 ref と、
    置き直したあとの画素全部を、差し替える前に読んでおいた SHA-256 と。
    合わなかったレイヤーの説明の一覧を返す（空なら、全部もどったことを確かめた）。"""
    failed = []
    for l, old, box, name, before in reversed(saved):
        try:
            l.set_file(old)
            same = symbols.same_pixels(rows(l), ref)
            put(l, *box)
            now = l.get_file()
            _, x, y = l.get_offsets()
            bad = symbols.verify_back(now.get_path() if now else None, (x, y, l.get_width(), l.get_height()),
                                      old.get_path() if old else None, box, same, layer_digest(l) == before)
        except Exception as e:
            bad = [gimp_io.short_error(e)]
        if bad:
            failed.append(f"{name}（{'。'.join(bad)}）")
    return failed


def swap(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "部品（リンクレイヤー）をまとめて差し替え", FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    try:
        found, by_id = links()
        parts = symbols.group_parts(found)
        lines = []
        for n, p in enumerate(parts, 1):
            imgs = {u["image_id"] for u in p["uses"]}
            lines.append(f"部品 {n}：{symbols.short_path(p['file'])}"
                         f"（{len(p['uses'])} か所・{len(imgs)} 枚の画像）")
            lines += [f"  {where(u)}" for u in p["uses"]]
        if not (g("part") or "").strip() and g("preview"):
            if not parts:
                raise ValueError("開いている画像に、リンクレイヤーがありません")
            lines.insert(0, "一覧だけ出しました（差し替える部品の番号と、新しい部品のファイル名を書くと、差し替える先を見られます）")
        else:
            k = symbols.parse_part(g("part"), len(parts))
            how = symbols.check_place(g("place"))
            part = parts[k]
            if not part["file"]:
                raise ValueError("この部品は、リンク先のファイルが読めません")
            new = symbols.new_part(symbols.folder_of(part["file"]), g("new_file"))
            blob, kind, nw, nh = symbols.read_part(new)
            turn = collage.jpeg_orientation(blob) if kind == "JPEG" else 1
            if turn != 1:      # リンクレイヤーは向きの印で回して読むが、ためしに開く file_load は回さないので、くらべられない
                raise ValueError(f"向きの印（EXIF の向き {turn}）がついた JPEG は、部品に使えません。向きをそろえて、印のない形で保存し直してください")
            sample = test_load(new, nw, nh)
            if str(new) == part["file"]:
                raise ValueError("新しい部品が、いまの部品と同じファイルです")
            targets, skipped = symbols.split_uses(part["uses"])
            if not targets:
                raise ValueError("差し替える先がありません。" + "。".join(skipped))
            rec = symbols.record(part["file"], str(new), symbols.digest(blob), how, targets)
            head = f"部品 {k + 1} を「{new}」（{kind}、{nw}×{nh}）に差し替える。置きかた：{PLACE_TEXT[how]}"
            if g("preview"):
                save_record(rec)
                lines = ["まだ差し替えていません（「見るだけ」をオフにすると、この一覧のレイヤーだけを差し替えます。一覧か、新しい部品のファイルの中身が変われば差し替えません）",
                         head] + [f"差し替える先：{where(u)}" for u in targets] + skipped
            else:
                diff = symbols.mismatch(saved_record(), rec)
                if diff:
                    raise ValueError("差し替えませんでした。" + "。".join(diff) + "。「見るだけ」からやり直してください")
                done, saved = [], []
                ref = link_rows(Gio.File.new_for_path(part["file"]))
                for u in targets:
                    l = by_id[u["layer_id"]]
                    _, x, y = l.get_offsets()
                    box = (x, y, l.get_width(), l.get_height())
                    im = l.get_image()
                    im.undo_group_start()
                    try:
                        saved.append((l, l.get_file(), box, where(u), layer_digest(l)))   # 差し替える前の画素も覚えておく
                        l.set_file(Gio.File.new_for_path(str(new)))     # 読めなくても True を返すことがあるので、あとで確かめる
                        now = l.get_file()
                        bad = symbols.verify_link(now.get_path() if now else None,
                                                  (l.get_width(), l.get_height()), str(new), (nw, nh))
                        if bad:
                            raise ValueError("差し替えたあとが合いません：" + "。".join(bad))
                        if not symbols.same_pixels(rows(l), sample):
                            raise ValueError("差し替えたあとの中身が、ためしに開いたときとちがいます"
                                             "（あいだに新しい部品のファイルが変わったのかもしれません）")
                        px, py, pw, ph = symbols.place(box, (l.get_width(), l.get_height()), how)
                        put(l, px, py, pw, ph)
                    except Exception as e:
                        drop_record()
                        failed = restore(saved, ref)
                        back = "差し替えたレイヤーは、もとのファイル・大きさ・位置・画素にもどったことを確かめました" if not failed else \
                            "もどしきれませんでした：" + "・".join(failed) + "。画像は保存せずに、部品のファイルを確かめてください"
                        raise Stopped(f"{where(u)}で止めました。{back}。止めたわけ：{gimp_io.short_error(e)}") from e
                    finally:
                        im.undo_group_end()
                    done.append(where(u))
                    lines.append(f"差し替えた：{where(u)}（{box[2]}×{box[3]} → {pw}×{ph}、位置 {box[0]},{box[1]} → {px},{py}）")
                drop_record()
                lines = [f"{len(targets)} か所を差し替えました（部品のファイルは変えていません。画像は保存していません）", head] + \
                        [t for t in lines if t.startswith("差し替えた：")] + skipped
    except Exception as e:
        text = str(e).replace("\n", " ")[:2000] if isinstance(e, Stopped) else gimp_io.short_error(e)   # もどしの結果は切らずに出す
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(text))
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.displays_flush()
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Symbols(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC]

    def do_create_procedure(self, name):
        if name != PROC:
            return None
        procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, swap, None)
        procedure.set_image_types("*")
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
        procedure.set_menu_label("部品（リンクレイヤー）をまとめて差し替え...")
        procedure.add_menu_path("<Image>/Image/GPM")              # ほかの画像も変えるツールは「画像」
        procedure.set_documentation("開いている画像のリンクレイヤーを部品ごとに一覧にし、選んだ部品を別の部品にまとめて差し替えます",
                                    "既定は見るだけです。部品のファイルは書きかえません。", None)
        procedure.set_attribution("GPM", "GPM", "2026")
        procedure.add_string_argument("part", "差し替える部品の番号（空なら一覧だけ）", None, "", GObject.ParamFlags.READWRITE)
        procedure.add_string_argument("new-file", "新しい部品のファイル名（いまの部品と同じフォルダ）", None, "",
                                      GObject.ParamFlags.READWRITE)
        place = Gimp.Choice.new()
        place.add("fit", 0, "前と同じ枠に収める（縦横比のまま・中心）", "")
        place.add("center", 1, "中心をそろえる（新しい部品の大きさのまま）", "")
        place.add("corner", 2, "左上をそろえる（GIMP のまま）", "")
        procedure.add_choice_argument("place", "置きかた", None, place, "fit", GObject.ParamFlags.READWRITE)
        procedure.add_boolean_argument("preview", "差し替えずに、一覧だけ見る", None, True, GObject.ParamFlags.READWRITE)
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        return procedure


Gimp.main(Symbols.__gtype__, sys.argv)
