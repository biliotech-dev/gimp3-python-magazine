#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-29：動画をレイヤーで開く・レイヤーを動画に書き出す（Photoshop のビデオレイヤーの代わり）

すること
- 動画の一部（始めの位置・長さ・1 秒あたりのフレーム）を取り出し、1 フレーム 1 レイヤーの新しい画像にする
  （いちばん下が 1 枚目。名前に「(100ms)」の形で時間を書くので、3-28 のツールや GIF の書き出しにそのまま使える）
- いちばん上の段のレイヤーを、名前の時間のとおりに MP4（H.264）か WebM（VP9）に書き出す
- どちらも既定は「見るだけ」。動画のファイルも、書き出す前の画像も変えない

決まり
- AI ではない。ffmpeg・ffprobe を外部コマンドとして呼ぶ（利用者が入れたもの。同梱しない）
- 引数はリストで渡し、シェルを通さない。時間の上限をつける。読む形式は ffprobe で調べて、決まった動画の形式だけにする
- 作業は一時フォルダで、終わったら消す。書き出す動画は上書きしない
"""
import shutil
import sys
import tempfile
from pathlib import Path

import gi
gi.require_version('Gimp', '3.0')
from gi.repository import Gimp, GLib, GObject, Gio

from gpm_core import export, framedelay, gimp_io, imageinfo, safety, videoio

PROC_OPEN = "plug-in-gpm-video-open"
PROC_EXPORT = "plug-in-gpm-video-export"
PLUG_IN_BINARY = "gpm-video"
OPEN_FIELDS = ["video", "start", "length", "fps", "preview", "ffmpeg"]
EXPORT_FIELDS = ["output-folder", "format", "default-delay", "preview", "ffmpeg"]
TIMEOUT_PROBE, TIMEOUT_WORK = 30, 300


def run_tool(args, cwd=None, timeout=TIMEOUT_WORK):
    r = safety.run_command(args, timeout=timeout, allowed=videoio.TOOLS, cwd=cwd)
    if r.returncode != 0:
        raise ValueError(f"ffmpeg が止まりました（終了コード {r.returncode}）：{videoio.short_stderr(r.stderr)}")
    return r


def open_video(procedure, config, data):
    g = config.get_property
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "動画をレイヤーで開く", OPEN_FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    img, work = None, None
    try:
        chosen = gimp_io.gfile_to_path(g("video"))
        path = videoio.check_input(chosen)
        ffmpeg, ffprobe = videoio.find_tools(g("ffmpeg"))
        r = safety.run_command(videoio.probe_args(ffprobe, path), timeout=TIMEOUT_PROBE, allowed=videoio.TOOLS)
        if r.returncode != 0:                                # 決まった形式でないもの・中身が動画でないもの
            raise videoio.VideoError(videoio.probe_error(r.stderr))
        probe = videoio.parse_probe(r.stdout)
        plan = videoio.plan_extract(probe, g("start"), g("length"), g("fps"))
        lines = [f"{path.name}：{probe.width}×{probe.height}、{probe.duration:.2f} 秒（形式 {probe.demuxer}）",
                 f"{plan.start:.2f} 秒から {plan.length:.2f} 秒を、1 秒に {plan.fps:g} 枚で取り出す：{plan.frames} 枚"
                 f"（1 枚 {plan.delay_ms}ms、メモリの目安 約 {plan.bytes / 1e6:,.1f}MB）"]
        if Path(chosen).parent != path.parent:            # 上のフォルダのリンクを解いたときだけ
            lines.append(f"選んだ動画は、本当の場所 {path.parent} から読みます（上のフォルダのリンクを解きました）")
        if g("preview"):
            lines.insert(0, "まだ開いていません（「見るだけ」をオフにすると開きます）")
        else:
            work = Path(tempfile.mkdtemp(prefix="gpm-video-"))
            run_tool(videoio.extract_args(ffmpeg, probe, path, plan), cwd=work)
            files = videoio.frame_files(work)
            if not files or len(files) > plan.frames:
                raise ValueError(f"取り出したフレームの数がおかしいです（{len(files)} 枚）")
            for f in files:                                      # 読む前に、大きさが動画と同じかを見出しで確かめる
                info = imageinfo.read_image_info(f)
                if (info.width, info.height) != (probe.width, probe.height):
                    raise ValueError("取り出したフレームの大きさが、動画とちがいます")
            img = Gimp.Image.new(probe.width, probe.height, Gimp.ImageBaseType.RGB)
            for i, f in enumerate(files, 1):                     # 1 枚目をいちばん下に
                layer = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(f)))
                layer.set_name(framedelay.compose(f"フレーム {i:03d}", plan.delay_ms, None))
                img.insert_layer(layer, None, 0)
            img.clean_all()
            lines.insert(0, f"{len(files)} 枚のレイヤーの画像を開きました（いちばん下が 1 枚目。音は入りません）")
            if g("run-mode") == Gimp.RunMode.INTERACTIVE:
                Gimp.Display.new(img)
    except Exception as e:
        if img is not None:
            img.delete()
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    if g("run-mode") == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    rv.insert(2, GObject.Value(Gimp.Image, img))
    return rv


def export_video(procedure, run_mode, image, drawables, config, data):
    g = config.get_property
    if run_mode == Gimp.RunMode.INTERACTIVE:
        if not gimp_io.show_dialog(procedure, config, "レイヤーを動画に書き出す", EXPORT_FIELDS, PLUG_IN_BINARY):
            return procedure.new_return_values(Gimp.PDBStatusType.CANCEL, None)
    work, out = None, None
    try:
        layers = list(reversed(image.get_layers()))            # いちばん下が 1 枚目
        default = g("default-delay")
        delays = [framedelay.split_name(l.get_name())[1] or default for l in layers]
        step, counts = videoio.frame_steps(delays)
        kind = g("format")
        w, h = image.get_width(), image.get_height()
        size = f"{w}×{h}" if (w, h) == (videoio.even(w), videoio.even(h)) else \
            f"{w}×{h} → {videoio.even(w)}×{videoio.even(h)}（偶数にそろえるため、右か下に黒い 1 画素を足す）"
        lines = [f"{len(layers)} 枚のフレーム、合計 {sum(delays) / 1000:.2f} 秒、1 フレーム {step}ms（{1000 / step:g} fps）、{size}"]
        if not g("preview"):
            ffmpeg, ffprobe = videoio.find_tools(g("ffmpeg"))
            out_dir = export.check_out_dir(gimp_io.gfile_to_path(g("output-folder")))
            work = Path(tempfile.mkdtemp(prefix="gpm-video-"))
            n = 0
            for layer, c in zip(layers, counts):
                frame = gimp_io.layer_to_image(image, layer, fit="canvas")
                if frame is None:
                    raise ValueError(f"「{safety.clean_text(layer.get_name())[:40]}」に中身がありません")
                try:
                    gimp_io.flatten_onto(frame, "#FFFFFF")            # 動画に透明はないので、白にする
                    first = work / f"{n + 1:06d}.png"
                    gimp_io.export_image(frame, first, "png")
                finally:
                    frame.delete()
                for k in range(1, c):                                # 同じ絵を、時間の分だけ並べる
                    shutil.copyfile(first, work / f"{n + 1 + k:06d}.png")
                n += c
            name = "out" + videoio.ENCODERS[kind][1]
            run_tool(videoio.encode_args(ffmpeg, kind, step, name), cwd=work)
            f = image.get_file()
            stem = Path(f.get_path()).stem if f is not None and f.get_path() else "video"
            out = export.reserve_output(out_dir, stem + videoio.ENCODERS[kind][1])
            shutil.copyfile(work / name, out)
            lines.insert(0, f"動画を書き出しました：{out.name}（{n} フレーム）")
        else:
            lines.insert(0, "まだ書き出していません（「見るだけ」をオフにすると書き出します）")
        for i, (l, d) in enumerate(zip(layers, delays), 1):
            lines.append(f"{i} 枚目：{d}ms「{safety.clean_text(l.get_name())[:40]}」")
    except Exception as e:
        if out is not None:
            try:
                out.unlink()
            except OSError:
                pass
        return procedure.new_return_values(Gimp.PDBStatusType.EXECUTION_ERROR, GLib.Error(gimp_io.short_error(e)))
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    if run_mode == Gimp.RunMode.INTERACTIVE:
        Gimp.message("\n".join(lines[:120]))
    rv = procedure.new_return_values(Gimp.PDBStatusType.SUCCESS, None)
    rv.insert(1, GObject.Value(GObject.TYPE_STRV, lines))
    return rv


def add_ffmpeg(procedure):
    procedure.add_string_argument("ffmpeg", "ffmpeg の場所（空なら PATH から探す）", None, "", GObject.ParamFlags.READWRITE)


class Video(Gimp.PlugIn):
    def do_set_i18n(self, name):
        return False

    def do_query_procedures(self):
        return [PROC_OPEN, PROC_EXPORT]

    def do_create_procedure(self, name):
        if name == PROC_OPEN:
            procedure = Gimp.Procedure.new(self, name, Gimp.PDBProcType.PLUGIN, open_video, None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.ALWAYS)
            procedure.set_menu_label("動画をレイヤーで開く...")
            procedure.add_menu_path("<Image>/File/GPM")         # 新しい画像を開くツールは「ファイル」
            procedure.set_documentation("動画の一部を、1 フレーム 1 レイヤーの新しい画像として開きます",
                                        "ffmpeg を使います。既定は見るだけ。音は入りません。", None)
            procedure.add_enum_argument("run-mode", "実行モード", None, Gimp.RunMode,
                                        Gimp.RunMode.NONINTERACTIVE, GObject.ParamFlags.READWRITE)
            procedure.add_file_argument("video", "動画のファイル", None, Gimp.FileChooserAction.OPEN, False, None,
                                        GObject.ParamFlags.READWRITE)
            procedure.add_double_argument("start", "始めの位置（秒）", None, 0.0, 86400.0, 0.0, GObject.ParamFlags.READWRITE)
            procedure.add_double_argument("length", "長さ（秒。0 なら最後まで）", None, 0.0, 86400.0, 3.0,
                                          GObject.ParamFlags.READWRITE)
            procedure.add_double_argument("fps", "1 秒あたりのフレーム", None, 0.1, 60.0, 10.0, GObject.ParamFlags.READWRITE)
            procedure.add_boolean_argument("preview", "開かずに、取り出す枚数を見るだけ", None, True, GObject.ParamFlags.READWRITE)
            add_ffmpeg(procedure)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
            procedure.add_image_return_value("image", "開いた画像", None, True, GObject.ParamFlags.READWRITE)
        elif name == PROC_EXPORT:
            procedure = Gimp.ImageProcedure.new(self, name, Gimp.PDBProcType.PLUGIN, export_video, None)
            procedure.set_sensitivity_mask(Gimp.ProcedureSensitivityMask.DRAWABLE | Gimp.ProcedureSensitivityMask.DRAWABLES |
                                           Gimp.ProcedureSensitivityMask.NO_DRAWABLES)
            procedure.set_image_types("*")
            procedure.set_menu_label("レイヤーを動画に書き出す...")
            procedure.add_menu_path("<Image>/File/GPM")         # ファイルを書くツールは「ファイル」
            procedure.set_documentation("いちばん上の段のレイヤーを、名前の時間のとおりに MP4 か WebM に書き出します",
                                        "ffmpeg を使います。既定は見るだけ。上書きしません。", None)
            fmt = Gimp.Choice.new()
            fmt.add("mp4", 0, "MP4（H.264）", "多くの再生ソフト・SNS で見られる")
            fmt.add("webm", 1, "WebM（VP9）", "ブラウザ向け")
            procedure.add_file_argument("output-folder", "書き出す先のフォルダ", None, Gimp.FileChooserAction.SELECT_FOLDER,
                                        False, None, GObject.ParamFlags.READWRITE)
            procedure.add_choice_argument("format", "動画の形式", None, fmt, "mp4", GObject.ParamFlags.READWRITE)
            procedure.add_int_argument("default-delay", "名前に時間がないフレームの時間（ms）", None, 20, 60000, 100,
                                       GObject.ParamFlags.READWRITE)
            procedure.add_boolean_argument("preview", "書き出さずに、フレームと時間を見るだけ", None, True,
                                           GObject.ParamFlags.READWRITE)
            add_ffmpeg(procedure)
            procedure.add_string_array_return_value("lines", "結果の文", None, GObject.ParamFlags.READWRITE)
        else:
            return None
        procedure.set_attribution("GPM", "GPM", "2026")
        return procedure


Gimp.main(Video.__gtype__, sys.argv)
