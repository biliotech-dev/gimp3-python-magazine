# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""拡大（core.upscale）。ステップ3-7 生成アップスケール。

- 最初の値は AI なし：GIMP の拡大（LoHalo）と、控えめなシャープ。この部品は大きさと設定を決めるだけ
- AI（Real-ESRGAN の ncnn 版、realesrgan-ncnn-vulkan）は、自分のパソコンに入れたものを
  GPM_AI_ALLOW_REAL_CALLS=1 のときだけ呼ぶ（DESIGN.md 7.1・ai_runner.Runner）。要実機確認
  - モデルは決めた 2 つだけ。モデルのファイル（.param と .bin）が、選んだフォルダにあり、
    .bin の SHA256 が、使う人が配布元で確かめて書いた値と同じときだけ動かす（その場でダウンロードしない）
  - 返ってきた画像は、大きさを確かめてから使う
- この部品はネットにつながない。キーも読まない
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
from pathlib import Path
from typing import List, Mapping, Optional, Tuple

from . import pngio
from .ai_runner import child_env
from .safety import MAX_PIXELS, MAX_SIDE, run_command

MAX_INPUT_SIDE = 2048           # AI に渡す画像の長い辺の上限（GPU のメモリが足りなくならないよう）
SCALES = (2, 3, 4)
MODELS = {                      # 名前 → 使える倍率。2026-11-17 に realesrgan-ncnn-vulkan の README で名前を確認
    "realesrgan-x4plus": (4,),
    "realesr-animevideov3": (2, 3, 4),
}
SHARP_MAX = 1.0                 # シャープの強さの上限（GIMP の unsharp-mask の scale）
HEX64 = re.compile(r"[0-9a-f]{64}")


class UpscaleError(ValueError):
    pass


def plan(w: int, h: int, scale: int) -> Tuple[int, int]:
    """拡大したあとの大きさ。GIMP の上限（1 億画素・一辺 30000px）を超えるなら、始める前に断る。"""
    if type(scale) is not int or scale not in SCALES:
        raise UpscaleError("倍率は 2・3・4 のどれかにしてください")
    nw, nh = w * scale, h * scale
    if nw > MAX_SIDE or nh > MAX_SIDE or nw * nh > MAX_PIXELS:
        raise UpscaleError(f"拡大すると {nw}×{nh}（{nw * nh:,} 画素）になり、上限（{MAX_PIXELS:,} 画素・一辺 {MAX_SIDE}px）"
                           "を超えます。範囲を選んで切り抜くか、倍率を下げてください")
    return nw, nh


def memory_mb(w: int, h: int, channels: int = 4) -> int:
    """8 ビットで持ったときの大きさ（MB）。目安。"""
    return w * h * channels // (1024 * 1024)


def check_sharp(amount: float) -> float:
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 0 <= amount <= SHARP_MAX:
        raise UpscaleError(f"シャープの強さは 0〜{SHARP_MAX} にしてください")
    return float(amount)


def halo(before: List[int], after: List[int]) -> Tuple[int, int]:
    """シャープのフチ。元のいちばん明るい値より明るい、または暗い値より暗い画素の（数, いちばん大きいはみ出し幅）。"""
    hi, lo = max(before), min(before)
    over = [max(v - hi, lo - v) for v in after if v > hi + 2 or v < lo - 2]
    return len(over), max(over, default=0)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


PER_SCALE_FILES = ("realesr-animevideov3",)   # ncnn 版の src/main.cpp：このモデルだけ「名前-x倍率」のファイルを読む


def model_files(model_dir: Path, model: str, scale: int) -> Tuple[Path, Path]:
    """ncnn 版が実際に読むファイル（2026-11-18 に src/main.cpp で確認）。SHA256 はこの .bin で確かめる。"""
    stem = f"{model}-x{scale}" if model in PER_SCALE_FILES else model
    return Path(model_dir) / f"{stem}.param", Path(model_dir) / f"{stem}.bin"


def upscale_command(exe: str, src: Path, dst: Path, model: str, scale: int, model_dir: Path) -> List[str]:
    return [exe, "-i", str(src), "-o", str(dst), "-n", model, "-s", str(scale), "-m", str(model_dir), "-f", "png"]


class RealEsrganCommand:
    """自分のパソコンに入れた realesrgan-ncnn-vulkan を、別のプロセスで動かす（要実機確認）。"""
    is_real = True
    name = "Real-ESRGAN（自分のパソコンの AI）"

    def __init__(self, exe: str, model: str, scale: int, model_dir: str, sha256: str,
                 env: Optional[Mapping[str, str]] = None):
        self.env = dict(os.environ if env is None else env)
        if model not in MODELS:
            raise UpscaleError(f"モデル「{model[:30]}」は使いません。使えるのは {'・'.join(MODELS)} だけです")
        if scale not in MODELS[model]:
            raise UpscaleError(f"{model} で使える倍率は {'・'.join(map(str, MODELS[model]))} です")
        if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():
            raise UpscaleError("realesrgan-ncnn-vulkan の実行ファイルを、絶対パスで選んでください（見つかりません）")
        if not model_dir or not Path(model_dir).is_absolute() or not Path(model_dir).is_dir():
            raise UpscaleError("モデルのフォルダを、絶対パスで選んでください（見つかりません）")
        param, bin_ = model_files(Path(model_dir), model, scale)
        if not param.is_file() or not bin_.is_file():
            raise UpscaleError(f"{param.name} と {bin_.name} が、モデルのフォルダにありません（その場ではダウンロードさせません）")
        want = (sha256 or "").strip().lower()
        if not HEX64.fullmatch(want):
            raise UpscaleError(f"モデル（{bin_.name}）の SHA256 を、配布元で確かめて 64 桁で書いてください")
        if sha256_file(bin_) != want:
            raise UpscaleError(f"モデル（{bin_.name}）の SHA256 が、書いた値と違います。使いません")
        self.exe, self.model, self.scale, self.model_dir = exe, model, scale, Path(model_dir)

    def segment(self, src: Path, dst: Path, timeout_sec: int) -> None:
        """ai_runner.Runner から呼ばれる（名前は Runner に合わせている）。"""
        res = run_command(upscale_command(self.exe, src, dst, self.model, self.scale, self.model_dir),
                          timeout=timeout_sec, env=child_env(self.env))
        if res.returncode != 0:
            raise UpscaleError(f"realesrgan-ncnn-vulkan が失敗しました（終了コード {res.returncode}）")


def png_size(head: bytes) -> Tuple[int, int, int]:
    """PNG の頭（IHDR）だけを読んで（幅, 高さ, チャンネル数）を返す。中身はほどかない（大きな画像でも速い）。"""
    if len(head) < 33 or head[:8] != pngio.SIGNATURE or head[12:16] != b"IHDR":
        raise UpscaleError("返ってきたファイルが PNG ではありません")
    mw, mh = struct.unpack(">II", head[16:24])
    depth, kind = head[24], head[25]
    if depth != 8 or kind not in pngio.CHANNELS:
        raise UpscaleError(f"返ってきた PNG の形（ビット深度 {depth}・色の種類 {kind}）は受け取りません")
    return mw, mh, pngio.CHANNELS[kind]


def check_result(head: bytes, w: int, h: int) -> Tuple[int, int, int]:
    """返ってきた PNG の大きさが、頼んだ大きさと同じか。（幅, 高さ, チャンネル数）を返す。"""
    mw, mh, ch = png_size(head)
    if (mw, mh) != (w, h):
        raise UpscaleError(f"返ってきた画像の大きさが違います（頼んだ {w}×{h}、返った {mw}×{mh}）")
    return mw, mh, ch


def check_ai_input(w: int, h: int) -> None:
    """AI に渡す前の大きさの確かめ。長い辺が MAX_INPUT_SIDE を超えるなら断る（縮めて渡すと拡大の意味がない）。"""
    if max(w, h) > MAX_INPUT_SIDE:
        raise UpscaleError(f"AI に渡す画像は長い辺 {MAX_INPUT_SIDE}px までです（いまは {w}×{h}）。範囲を選んで切り抜いてください")


class PixelCopy:
    """ドット絵用：1 画素を scale×scale にそのまま広げる（手元の計算。AI ではない）。

    AI と同じ受け渡しの道（PNG を渡して PNG を受け取る）を通る。返すのは色だけ（透明は GIMP 側で戻す）。
    """
    is_real = False
    name = "ドット絵のまま拡大（手元の計算）"

    def __init__(self, scale: int):
        if type(scale) is not int or scale not in SCALES:
            raise UpscaleError("倍率は 2・3・4 のどれかにしてください")
        self.scale = scale

    def segment(self, src: Path, dst: Path, timeout_sec: int) -> None:
        w, h, ch, rows = pngio.read(Path(src).read_bytes())
        s = self.scale
        if w * s * h * s > pngio.MAX_PIXELS:
            raise UpscaleError(f"ドット絵の拡大は {pngio.MAX_PIXELS:,} 画素までです（{w * s}×{h * s}）")
        px = pngio.to_rgba(w, ch, rows)
        out = []
        for line in px:
            row = bytes(c for p in line for c in p[:3] * s)
            out.extend([row] * s)
        Path(dst).write_bytes(pngio.write(w * s, h * s, 3, out))
