#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-30：タイムラプス（制作の途中を記録して、動画にする）

すること
- 「タイムラプスに 1 枚記録」：見えている状態を 1 枚の PNG にして、保存した XCF の横の「<名前>-timelapse」に
  0001.png、0002.png… と足す（長い辺 1920 まで。元の画像は変えない。上書きしない）
- 「タイムラプスを動画に書き出す」：記録を番号の順に MP4（H.264）か WebM（VP9）にする。既定は「見るだけ」

決まり
- AI ではない。ffmpeg を外部コマンドとして呼ぶ（利用者が入れたもの。同梱しない。3-29 と同じ）
- 記録は自動では取らない（GIMP のプラグインには、絵が変わるたびに呼ばれるしくみがない）。区切りごとに手で記録する
- 動画にするときは、一時フォルダに 000001.png… と抜けのない番号で並べ直し、同じ大きさのキャンバスの真ん中に置く
"""
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, gimp_io, imageinfo, safety, timelapse, videoio

PROC_SNAP = "plug-in-gpm-timelapse-snap"
PROC_EXPORT = "plug-in-gpm-timelapse-export"
PLUG_IN_BINARY = "gpm-timelapse"
EXPORT_FIELDS = ["frame-ms", "hold-ms", "format", "preview", "ffmpeg"]
TIMEOUT_WORK = 600


def snap(procedure, run_mode, image, drawables, config, data):
    copy = None
    try:
        saved = gimp_io.source_path(image)
        folder = timelapse.snap_folder(saved)
        if not folder.exists():
            folder.mkdir()
        timelapse.next_snap(folder)                              # 9999 枚・リンクの番号を先に確かめる
        copy = gimp_io.visible_copy(image, "png")                # 元の画像は変えない
        w, h = timelapse.snap_size(copy.get_width(), copy.get_height())
        gimp_io.scale_to(copy, w, h)
        with tempfile.TemporaryDirectory(prefix="gpm-timelapse-") as tmp:
            tmp_png = Path(tmp) / "snap.png"                     # GIMP は自分だけの一時フォルダに書く
            gimp_io.export_image(copy, tmp_png, "png")
            data = tmp_png.read_bytes()
        out = timelapse.write_snap(folder, data)                 # リンクをたどらずに開いたフォルダへ、上書きせずに書く
        lines = [f"記録しました：{folder.name}/{out.name}（{w}×{h}）"]
        if Path(saved).parent != folder.parent:            # 上のフォルダのリンクを解いたときだけ
            lines.append(f"記録のフォルダは、本当の場所 {folder.parent} に作りました（上のフォルダのリンクを解きました）")
    except Exception as e:
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        if copy is not None:
            copy.delete()
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def export_timelapse(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "タイムラプスを動画に書き出す", EXPORT_FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    work, out = None, None
    try:
        saved = gimp_io.source_path(image)
        folder = timelapse.snap_folder(saved)
        snaps = timelapse.list_snaps(folder)
        sizes = []
        for p in snaps:                                           # 開く前に、見出しで大きさを確かめる
            info = imageinfo.read_image_info(p)
            safety.check_image_size(info.width, info.height)
            sizes.append((info.width, info.height))
        cw, ch = timelapse.target_canvas(sizes)
        delays, step, counts = timelapse.plan_delays(len(snaps), g("frame-ms"), g("hold-ms"))
        kind = g("format")
        lines = [f"記録 {len(snaps)} 枚（{snaps[0].name}〜{snaps[-1].name}）、合計 {sum(delays) / 1000:.2f} 秒、"
                 f"1 フレーム {step}ms、動画の大きさ {cw}×{ch}"]
        other = [f"{p.name}：{w}×{h}" for p, (w, h) in zip(snaps, sizes) if (w, h) != (cw, ch)]
        if other:
            lines.append(f"動画の大きさとちがう記録 {len(other)} 枚は、伸ばさずに真ん中に置きます（すき間は白）："
                         + "、".join(other[:5]) + (" …" if len(other) > 5 else ""))
        if not g("preview"):
            ffmpeg, _ = videoio.find_tools(g("ffmpeg"))
            work = Path(tempfile.mkdtemp(prefix="gpm-timelapse-"))
            n = 0
            for p, (w, h), c in zip(snaps, sizes, counts):
                nw, nh, x, y = timelapse.place(w, h, cw, ch)
                canvas = Gimp.Image.new(cw, ch, Gimp.ImageBaseType.RGB)
                try:
                    layer = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, canvas, Gio.File.new_for_path(str(p)))
                    canvas.insert_layer(layer, None, 0)
                    if (nw, nh) != (w, h):
                        layer.scale(nw, nh, False)
                    layer.set_offsets(x, y)
                    gimp_io.flatten_onto(canvas, "#FFFFFF")
                    first = work / f"{n + 1:06d}.png"            # 抜けのない番号に並べ直す
                    gimp_io.export_image(canvas, first, "png")
                finally:
                    canvas.delete()
                for k in range(1, c):
                    shutil.copyfile(first, work / f"{n + 1 + k:06d}.png")
                n += c
            name = "out" + videoio.ENCODERS[kind][1]
            r = safety.run_command(videoio.encode_args(ffmpeg, kind, step, name), timeout=TIMEOUT_WORK,
                                   allowed=videoio.TOOLS, cwd=work)
            if r.returncode != 0:
                raise ValueError(f"ffmpeg が止まりました（終了コード {r.returncode}）：{videoio.short_stderr(r.stderr)}")
            out = export.reserve_output(saved.parent, timelapse.output_name(saved, videoio.ENCODERS[kind][1]))
            shutil.copyfile(work / name, out)
            lines.insert(0, f"タイムラプスを書き出しました：{out.name}（{n} フレーム）")
        else:
            lines.insert(0, "まだ書き出していません（「見るだけ」をオフにすると書き出します）")
    except Exception as e:
        if out is not None:
            export.release_output(out)
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


class Timelapse(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_SNAP, PROC_EXPORT]

    def do_create_procedure(self, name):
        if name == PROC_SNAP:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, snap, None)
            procedure.set_menu_label("タイムラプスに 1 枚記録")
            procedure.set_documentation("見えている状態を 1 枚の PNG にして、XCF の横の「<名前>-timelapse」に足します",
                                        "元の画像は変えません。上書きしません。", None)
        elif name == PROC_EXPORT:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, export_timelapse, None)
            procedure.set_menu_label("タイムラプスを動画に書き出す...")
            procedure.set_documentation("記録を番号の順に MP4 か WebM にします",
                                        "ffmpeg を使います。既定は見るだけ。上書きしません。", None)
            fmt = Gimp.Choice.new()
            fmt.add("mp4", 0, "MP4（H.264）", "多くの再生ソフト・SNS で見られる")
            fmt.add("webm", 1, "WebM（VP9）", "ブラウザ向け")
            procedure.add_int_argument("frame-ms", "1 枚の時間（ms）", None, 20, 10000, 200, GObject.ParamFlags.READWRITE)
            procedure.add_int_argument("hold-ms", "最後の 1 枚の時間（ms）", None, 20, 60000, 1000,
                                       GObject.ParamFlags.READWRITE)
            procedure.add_choice_argument("format", "動画の形式", None, fmt, "mp4", GObject.ParamFlags.READWRITE)
            procedure.add_boolean_argument("preview", "書き出さずに、枚数と時間を見るだけ", None, True,
                                           GObject.ParamFlags.READWRITE)
            procedure.add_string_argument("ffmpeg", "ffmpeg の場所（空なら PATH から探す）", None, "",
                                          GObject.ParamFlags.READWRITE)
        else:
            return None
        procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                       Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
        procedure.set_image_types("*")
        procedure.add_menu_path("<Image>/File/GPM")             # ファイルを書くツールは「ファイル」
        procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        procedure.set_attribution("GPM", "GPM", "2026")
        return procedure


Gimp.main(Timelapse.__gtype__, sys.argv)
