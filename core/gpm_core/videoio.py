# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ3-29・3-30：動画とレイヤーの行き来（ffmpeg を外部コマンドとして呼ぶ。GIMP なしで動く部分）。

決まり
- ffmpeg・ffprobe は、利用者が入れたものを使う（同梱しない。ライセンスは LGPL/GPL）。名前が ffmpeg・ffprobe のものだけ
- 引数はいつもリストで渡し、シェルを通さない。時間の上限をつける（safety.run_command）
- 入力は「file:」をつけた絶対パスにする（「http:」や「-」で始まる名前を、場所や設定として読ませない）
- 入力の形式は ffprobe で調べ、決まった動画の形式だけを通す。取り出すときも、その形式を -f で決めて読む
  （拡張子が .mp4 でも、中身が concat の台本だと、同じフォルダのほかのファイルを読みこむため）
- 作業は一時フォルダで、ファイルの名前はこの部品が決めた数字だけにする（名前の「%」を、ffmpeg が番号の形として読まないように）
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
from dataclasses import dataclass
from functools import reduce
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .safety import check_image_size, chosen_base

EXTS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".gif", ".avi")
# ffprobe の format_name → 読むときに -f で決める形式
FORMATS = {"mov,mp4,m4a,3gp,3g2,mj2": "mov", "matroska,webm": "matroska", "gif": "gif", "avi": "avi"}
# ffmpeg・ffprobe に読ませてよい形式（-format_whitelist）。形式を調べる段階で、concat や HLS を開かせない
FORMAT_WHITELIST = ",".join(dict.fromkeys(FORMATS.values()))
MAX_FRAMES = 300                 # 開くときのフレーム（レイヤー）の数
MAX_BYTES = 512 * 1024 * 1024    # 開いたときの画素のデータの目安（幅×高さ×4×フレーム）。3-24 と同じ 512MiB
MAX_FILE = 2 * 1024 ** 3         # 動画のファイルは 2GB まで
MAX_OUT_FRAMES = 6000            # 書き出すときの、同じ絵を並べたあとのフレームの数
MIN_STEP_MS = 20                 # 書き出すときの 1 フレーム（50 fps まで）
TOOLS = ("ffmpeg", "ffmpeg.exe", "ffprobe", "ffprobe.exe")
ENCODERS = {"mp4": ("libx264", ".mp4"), "webm": ("libvpx-vp9", ".webm")}


class VideoError(ValueError):
    pass


def find_tools(ffmpeg: str = "") -> Tuple[str, str]:
    """ffmpeg と ffprobe の場所。ffmpeg を指定したときは、同じフォルダの ffprobe を使う。"""
    if ffmpeg:
        p = Path(ffmpeg)
        if p.name not in TOOLS[:2] or not p.is_file():
            raise VideoError("ffmpeg の場所には、ffmpeg（Windows では ffmpeg.exe）のファイルを選んでください")
        probe = p.with_name("ffprobe" + p.suffix)
        if not probe.is_file():
            raise VideoError("ffmpeg と同じフォルダに ffprobe が見つかりません")
        return str(p), str(probe)
    a, b = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not a or not b:
        raise VideoError("ffmpeg が見つかりません。ffmpeg を入れるか、ffmpeg の場所を選んでください")
    return a, b


def check_input(path) -> Path:
    p = Path(path)
    if p.is_symlink():
        raise VideoError("リンクのファイルは使いません。元のファイルを選んでください")
    try:
        p = chosen_base(p.parent) / p.name          # 選んだファイルのフォルダより上のリンクは、ここで 1 回だけ解く
    except FileNotFoundError:
        raise VideoError("動画のファイルが見つかりません") from None
    except ValueError as e:
        raise VideoError(str(e)) from None
    if not p.is_file():
        raise VideoError("動画のファイルが見つかりません")
    if p.suffix.lower() not in EXTS:
        raise VideoError(f"動画の拡張子は {'・'.join(EXTS)} だけです")
    if p.stat().st_size > MAX_FILE:
        raise VideoError("動画のファイルが大きすぎます（2GB まで）")
    return p.resolve()


def as_input(path: Path) -> str:
    return "file:" + str(Path(path).resolve())


def probe_args(ffprobe: str, path: Path) -> List[str]:
    return [ffprobe, "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", FORMAT_WHITELIST,
            "-show_entries", "format=format_name,duration:stream=codec_type,width,height,avg_frame_rate,nb_frames",
            "-of", "json", as_input(path)]


def probe_error(stderr: str) -> str:
    """ffprobe が失敗したときの文（英語のエラーは出さない）。"""
    if "not on whitelist" in (stderr or ""):
        return "この形式は読みません。MP4・MOV・WebM・MKV・GIF・AVI の動画だけです"
    return "動画として読めませんでした（中身が動画か確かめてください）"


@dataclass
class Probe:
    format_name: str
    demuxer: str
    width: int
    height: int
    fps: float
    duration: float


def _rate(text: str) -> float:
    m = re.fullmatch(r"(\d+)/(\d+)", text or "")
    if m and int(m.group(2)):
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def parse_probe(text: str) -> Probe:
    """ffprobe の JSON から。決まった形式の動画でなければ VideoError。"""
    try:
        data = json.loads(text or "{}")
    except ValueError:
        raise VideoError("動画の情報が読めませんでした") from None
    fmt = str(data.get("format", {}).get("format_name", ""))
    if not fmt:
        raise VideoError("動画として読めませんでした（中身が動画か確かめてください）")
    if fmt not in FORMATS:
        raise VideoError(f"この形式は読みません（{fmt[:40]}）。MP4・MOV・WebM・MKV・GIF・AVI の動画だけです")
    v = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    if not v:
        raise VideoError("映像の入っていないファイルです")
    s = v[0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    try:
        check_image_size(w, h, max_pixels=8_294_400, max_side=7680)      # 4K（3840×2160）の画素数まで
    except ValueError as e:
        raise VideoError(f"動画の大きさ：{e}") from None
    fps = _rate(s.get("avg_frame_rate", ""))
    try:
        dur = float(data["format"].get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur <= 0 or not math.isfinite(dur):
        raise VideoError("動画の長さが分かりません")
    return Probe(fmt, FORMATS[fmt], w, h, fps if 0 < fps <= 240 else 0.0, dur)


@dataclass
class ExtractPlan:
    start: float
    length: float
    fps: float
    frames: int
    delay_ms: int
    bytes: int


def plan_extract(p: Probe, start: float, length: float, fps: float) -> ExtractPlan:
    """取り出すフレームの数を、取り出す前に決める（フレームの数とメモリの目安の上限）。"""
    if not 0 <= start < p.duration:
        raise VideoError(f"始めの位置は 0〜{p.duration:.1f} 秒です")
    if not 0.1 <= fps <= 60:
        raise VideoError("1 秒あたりのフレームは 0.1〜60 です")
    rest = p.duration - start
    length = rest if length <= 0 else min(length, rest)
    frames = max(1, math.ceil(length * fps - 1e-9))
    need = frames * p.width * p.height * 4
    if frames > MAX_FRAMES:
        raise VideoError(f"フレームが多すぎます（{length:.1f} 秒×{fps:g} で {frames} 枚。{MAX_FRAMES} 枚まで）。"
                         "長さを短くするか、1 秒あたりのフレームを減らしてください")
    if need > MAX_BYTES:
        raise VideoError(f"開くと大きすぎます（{p.width}×{p.height}×{frames} 枚で約 {need / 1e6:,.0f}MB。"
                         f"{MAX_BYTES // 2 ** 20}MiB まで）")
    return ExtractPlan(start, length, fps, frames, max(10, round(1000 / fps)), need)


def extract_args(ffmpeg: str, p: Probe, path: Path, plan: ExtractPlan) -> List[str]:
    """一時フォルダ（cwd）に 000001.png… を書く引数。音は使わない。上書きしない（-n）。"""
    return [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-protocol_whitelist", "file",
            "-format_whitelist", FORMAT_WHITELIST, "-f", p.demuxer, "-ss", f"{plan.start:.3f}", "-t", f"{plan.length:.3f}", "-i", as_input(path),
            "-an", "-vf", f"fps={plan.fps:g}", "-frames:v", str(plan.frames), "-n", "%06d.png"]


def frame_files(folder: Path) -> List[Path]:
    """この部品が書かせた 000001.png… だけを、番号の順に。"""
    return sorted((q for q in Path(folder).iterdir() if re.fullmatch(r"\d{6}\.png", q.name) and q.is_file()),
                  key=lambda q: int(q.stem))


# ---- 書き出す

def even(n: int) -> int:
    return n + (n & 1)


def frame_steps(delays_ms: Sequence[int]) -> Tuple[int, List[int]]:
    """各フレームの時間 → (1 フレームの ms, 各フレームを何回並べるか)。1 フレームは時間の最大公約数（20ms 以上）。"""
    if not delays_ms:
        raise VideoError("フレーム（いちばん上の段のレイヤー）がありません")
    step = max(MIN_STEP_MS, reduce(math.gcd, delays_ms))
    counts = [max(1, round(d / step)) for d in delays_ms]
    if sum(counts) > MAX_OUT_FRAMES:
        raise VideoError(f"書き出すフレームが多すぎます（{sum(counts)} 枚。{MAX_OUT_FRAMES} 枚まで）")
    return step, counts


def encode_args(ffmpeg: str, kind: str, step_ms: int, out_name: str) -> List[str]:
    """一時フォルダ（cwd）の 000001.png… から動画を作る引数。幅と高さは偶数にそろえる（足りない 1 画素は黒）。"""
    if kind not in ENCODERS:
        raise VideoError("書き出す形式は mp4 か webm です")
    codec = ENCODERS[kind][0]
    if not re.fullmatch(r"out\.(mp4|webm)", out_name):
        raise VideoError("書き出す名前がちがいます")
    fps = f"1000/{step_ms}"
    return [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-protocol_whitelist", "file",
            "-framerate", fps, "-i", "%06d.png", "-an",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,format=yuv420p", "-c:v", codec, "-r", fps, "-n", out_name]


def stream_args(ffprobe: str, path: Path) -> List[str]:
    return [ffprobe, "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", FORMAT_WHITELIST, "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,nb_read_frames,avg_frame_rate:format=duration,format_name",
            "-of", "json", as_input(path)]


def parse_stream(text: str) -> dict:
    """書き出した動画の確かめ用：幅・高さ・フレームの数・fps・長さ。"""
    d = json.loads(text)
    s = d["streams"][0]
    return {"width": int(s["width"]), "height": int(s["height"]), "frames": int(s.get("nb_read_frames") or 0),
            "fps": round(_rate(s.get("avg_frame_rate", "")), 3), "duration": round(float(d["format"]["duration"]), 3)}


def short_stderr(text: str, limit: int = 200) -> str:
    """ffmpeg の英語のエラーの最後の行（場所は名前だけにする）。"""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    last = lines[-1] if lines else "（ffmpeg の出力なし）"
    last = re.sub(r"(/[^ :]+)+/", "", last)
    return last[:limit]
