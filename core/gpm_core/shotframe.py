# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""おしゃれスクショ（ウィンドウ枠・影・背景）の配置を計算する（core.export）。標準ライブラリだけで動く。

ステップ2-10 で使う。GIMP の中で塗る処理は、プラグインの側に置く。

- 枠：3 つの丸のついた窓（dots）／丸のない窓（bar）／枠なし（none）
- 背景：2 色のグラデーション（同じ色なら単色）。比率（自動・1:1・4:5・16:9）は、足して合わせる。切り取らない
- 影：ぼかしの大きさと、下へのずれ。角の丸み
- 枠は飾りで、写っている情報を隠さない。隠したいところは、先に不透明な色で塗りつぶしてから使う（T09）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from .text import check_color

FRAMES = ("dots", "bar", "none")
FRAME_NAMES = {"dots": "3 つの丸のついた窓", "bar": "丸のない窓", "none": "枠なし（角と影だけ）"}
THEMES = {"light": ("#F3F3F3", "#D9D9D9"), "dark": ("#2B2B2B", "#444444")}   # (窓の上の帯, 帯の下の線)
THEME_NAMES = {"light": "明るい", "dark": "暗い"}
RATIOS = {"auto": None, "1:1": (1, 1), "4:5": (4, 5), "16:9": (16, 9)}
RATIO_NAMES = {"auto": "自動（まわりの余白だけ）", "1:1": "1:1（正方形）", "4:5": "4:5（縦長）", "16:9": "16:9（横長）"}
DOT_COLORS = ("#FF5F57", "#FEBC2E", "#28C840")
MAX_SHOT_SIDE = 8000
MAX_OUT_SIDE = 12000
MAX_PADDING = 400
MAX_RADIUS = 40
MAX_SHADOW = 80


class FrameError(ValueError):
    """設定が決まりに合わないときのエラー。"""


def _int(v, lo, hi, label):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise FrameError(f"{label}は {lo}〜{hi} です")
    return v


@dataclass
class Plan:
    width: int            # できあがりの幅
    height: int
    x: int                # 窓の左上（帯を含む）
    y: int
    win_w: int            # 窓の幅（スクショの幅と同じ）
    win_h: int            # 窓の高さ（帯 + スクショ）
    bar: int              # 上の帯の高さ（枠なしなら 0）
    radius: int           # 角の丸み（実際に使う値）
    shadow: int           # 影のぼかし
    shadow_dy: int        # 影の下へのずれ
    dots: List[Tuple[int, int, int, str]]   # (左, 上, 直径, 色)


def bar_height(shot_w: int) -> int:
    """上の帯の高さ。幅 1200px で 32px を目安に、20〜56px。"""
    return max(20, min(56, round(shot_w * 32 / 1200)))


def make_plan(shot_w: int, shot_h: int, frame: str = "dots", padding: int = 64, radius: int = 12,
              shadow: int = 24, ratio: str = "auto") -> Plan:
    if frame not in FRAMES:
        raise FrameError("枠の種類が正しくありません")
    if ratio not in RATIOS:
        raise FrameError("比率が正しくありません")
    _int(shot_w, 1, MAX_SHOT_SIDE, "スクショの幅")
    _int(shot_h, 1, MAX_SHOT_SIDE, "スクショの高さ")
    padding = _int(padding, 0, MAX_PADDING, "まわりの余白")
    radius = _int(radius, 0, MAX_RADIUS, "角の丸み")
    shadow = _int(shadow, 0, MAX_SHADOW, "影のぼかし")
    bar = 0 if frame == "none" else bar_height(shot_w)
    win_w, win_h = shot_w, shot_h + bar
    radius = min(radius, win_w // 4, win_h // 4)          # 小さな画像で、角が丸ごと消えないように
    dy = shadow // 3
    need_w = win_w + 2 * padding
    need_h = win_h + 2 * padding + dy                       # 影が下にずれる分を足す
    W, H = need_w, need_h
    r = RATIOS[ratio]
    if r:
        rw, rh = r
        if W * rh < H * rw:          # 横が足りない
            W = -(-H * rw // rh)
        else:
            H = -(-W * rh // rw)
    if W > MAX_OUT_SIDE or H > MAX_OUT_SIDE:
        raise FrameError(f"できあがりが大きすぎます（{W}x{H}。1 辺 {MAX_OUT_SIDE}px まで）。余白を小さくしてください")
    x = (W - win_w) // 2
    y = (H - win_h - dy) // 2
    dots = []
    if frame == "dots":
        d = max(8, round(bar * 0.38))
        gap = round(d * 0.65)
        left = x + round(bar * 0.5)
        top = y + (bar - d) // 2
        if left + 3 * d + 2 * gap <= x + win_w - round(bar * 0.5):      # 入りきらない細い画像では描かない
            dots = [(left + i * (d + gap), top, d, c) for i, c in enumerate(DOT_COLORS)]
    return Plan(W, H, x, y, win_w, win_h, bar, radius, shadow, dy, dots)


def check_colors(c1: str, c2: str) -> Tuple[str, str]:
    try:
        return check_color(c1), check_color(c2)
    except ValueError:
        raise FrameError("背景の色は #RRGGBB の形（例：#6EA8FE）で書いてください") from None


def describe(p: Plan, frame: str) -> str:
    return (f"{p.width}x{p.height}（窓 {p.win_w}x{p.win_h}・帯 {p.bar}px・角 {p.radius}px・影 {p.shadow}px）"
            f"／{FRAME_NAMES[frame]}")
