# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""画素の計算（core.platform）。標準ライブラリだけで動く。

ステップ1-15（ステッカーの白フチ）と1-16（ピクセルアート）で使う。

- 透明度（アルファ）から、白フチの元になる形を決める（半透明のかすかな影を、形に入れない）
- ピクセルアートの倍率は、整数だけにする
- パレットのファイル（.gpl）は、信用しないファイルとして、自分で読む（大きさ・行数・色の数に上限）
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

from .safety import check_image_size

# ---- ステップ1-15：白フチ ---------------------------------------------------


def threshold_table(threshold: int) -> bytes:
    """bytes.translate() 用の表。透明度が threshold 以上なら 255、それより下なら 0。"""
    if isinstance(threshold, bool) or not isinstance(threshold, int) or not 1 <= threshold <= 255:
        raise ValueError("透明度のしきい値は 1〜255 にしてください")
    return bytes(255 if v >= threshold else 0 for v in range(256))


def mask_from_alpha(alpha: bytes, threshold: int) -> bytes:
    """1画素1バイトの透明度から、形のマスク（0 か 255）を作る。"""
    return bytes(alpha).translate(threshold_table(threshold))


def transparency_ratio(alpha: bytes) -> float:
    """完全に透明な画素の割合（0〜1）。"""
    if not alpha:
        return 0.0
    return bytes(alpha).count(0) / len(alpha)


def sticker_pad(border_px: int) -> int:
    """白フチがキャンバスの端で切れないよう、まわりに足す幅（px）。"""
    if border_px < 1:
        raise ValueError("白フチの幅は 1px 以上にしてください")
    return border_px + max(4, border_px // 10)


# ---- ステップ1-16：ピクセルアート ----------------------------------------------

MAX_SOURCE_SIDE = 1024             # 元の絵の長い辺の上限（ドット絵を想定）
MAX_SCALE = 16
MAX_PALETTE_BYTES = 64 * 1024
MAX_PALETTE_COLORS = 256
MAX_PALETTE_LINES = 2000
_RGB_LINE = re.compile(r"\s*([0-9]{1,3})\s+([0-9]{1,3})\s+([0-9]{1,3})(?:\s+.*)?")


def integer_scale(width: int, height: int, scale: int, fit_long_edge: int = 0) -> Tuple[int, int, int]:
    """整数の倍率と、拡大後の大きさ (倍率, 幅, 高さ)。

    fit_long_edge が 0 でなければ、長い辺がそれを超えない、いちばん大きい整数倍にする。
    """
    if min(width, height) <= 0:
        raise ValueError("幅と高さは1以上にしてください")
    if max(width, height) > MAX_SOURCE_SIDE:
        raise ValueError(f"元の絵が大きすぎます（長い辺 {MAX_SOURCE_SIDE}px まで。ドット絵を想定しています）")
    if isinstance(scale, bool) or not isinstance(scale, int) or not 1 <= scale <= MAX_SCALE:
        raise ValueError(f"倍率は 1〜{MAX_SCALE} の整数にしてください")
    if fit_long_edge:
        scale = min(scale, fit_long_edge // max(width, height))
        if scale < 1:
            raise ValueError("長い辺の上限が、元の絵より小さくなっています")
    w, h = width * scale, height * scale
    check_image_size(w, h)
    return scale, w, h


def parse_gpl(text: str) -> List[Tuple[int, int, int]]:
    """GIMP のパレット（.gpl）の文字から、色の一覧を読む。

    - 1行目は "GIMP Palette" でなければ断る
    - Name: / Columns: / # の行は飛ばす。それ以外で読めない行は断る
    - 色は 256 個まで。0〜255 の外は断る。同じ色は1つにまとめる
    """
    if len(text) > MAX_PALETTE_BYTES:
        raise ValueError("パレットのファイルが大きすぎます")
    lines = text.splitlines()
    if len(lines) > MAX_PALETTE_LINES:
        raise ValueError("パレットの行が多すぎます")
    if not lines or lines[0].strip() != "GIMP Palette":
        raise ValueError("GIMP のパレット（1行目が GIMP Palette）ではありません")
    colors: List[Tuple[int, int, int]] = []
    for n, line in enumerate(lines[1:], start=2):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("Name:") or s.startswith("Columns:"):
            continue
        m = _RGB_LINE.fullmatch(line)
        if not m:
            raise ValueError(f"パレットの {n} 行目が読めません")
        rgb = tuple(int(v) for v in m.groups())
        if max(rgb) > 255:
            raise ValueError(f"パレットの {n} 行目の数字が 0〜255 の外です")
        if rgb not in colors:
            colors.append(rgb)
        if len(colors) > MAX_PALETTE_COLORS:
            raise ValueError(f"パレットの色は {MAX_PALETTE_COLORS} 個までです")
    if len(colors) < 2:
        raise ValueError("パレットの色が2つ以上ありません")
    return colors


def read_gpl_file(path) -> List[Tuple[int, int, int]]:
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ValueError("パレットのファイルが見つかりません（リンクは読みません）")
    if p.suffix.lower() != ".gpl":
        raise ValueError("パレットは .gpl のファイルを選んでください")
    if p.stat().st_size > MAX_PALETTE_BYTES:
        raise ValueError("パレットのファイルが大きすぎます")
    return parse_gpl(p.read_text(encoding="utf-8", errors="strict"))


def hex_color(rgb: Tuple[int, int, int]) -> str:
    return "#%02X%02X%02X" % rgb
