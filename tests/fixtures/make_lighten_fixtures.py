#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-16（比較明合成）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

すべて作り物。実在の空や場所ではない。
- stars/：夜空の連続写真の代わり（320x240 の PNG を 10 枚）。空は暗い紺、下は黒い地面と、明かりのついた窓 1 つ。
  星 14 個が、画面の上の外にある点（北極星の代わり）を中心に、1 枚ごとに 2.5 度ずつ回る
  - f01.png には、作り物の位置情報（Exif の GPS）をつける（できた画像に残らないかを見る）
  - f06.png だけは、車のライトが入った写真の代わり（空が明るく、地面に光の帯）
  - portrait.png（240x320。縦の写真）・small.png（300x200）・memo.txt も入れる（飛ばされるか）
- smooth/：同じ星を、0.5 度ずつ回した 10 枚（すき間の少ない線になる）
- jpg/：stars の f01〜f03 を JPEG にしたもの
- expected_clean.png：stars の f06 を除いた 9 枚を、画素ごと・色ごとに明るいほうを取ったもの（Pillow の ImageChops.lighter）
- expected_all.png：10 枚全部の、同じもの

使い方:
    python3 tests/fixtures/make_lighten_fixtures.py
"""
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

BASE = Path(__file__).resolve().parent / "step02" / "lighten"
W, H = 320, 240
POLE = (170, -60)
GPS_IFD = 0x8825
STARS = [(70 + 9 * i, (i * 47) % 360) for i in range(14)]         # (中心からの距離, 最初の角度)


def frame(step_deg, k, car=False):
    sky = (60, 62, 74) if car else (8, 10, 24)
    im = Image.new("RGB", (W, H), sky)
    d = ImageDraw.Draw(im)
    for r, a0 in STARS:
        a = math.radians(a0 + step_deg * k)
        x, y = POLE[0] + r * math.cos(a), POLE[1] + r * math.sin(a)
        if 0 <= x < W and 0 <= y < H - 60:
            d.rectangle([round(x) - 1, round(y) - 1, round(x) + 1, round(y) + 1], fill=(230, 232, 255))
    d.rectangle([0, H - 60, W - 1, H - 1], fill=(0, 0, 0))                # 地面
    d.rectangle([240, H - 40, 245, H - 37], fill=(200, 170, 60))         # 明かりのついた窓
    if car:
        d.rectangle([0, H - 20, W - 1, H - 16], fill=(255, 210, 160))    # 車のライトの帯
    return im


def main():
    stars, smooth, jpg = BASE / "stars", BASE / "smooth", BASE / "jpg"
    for p in (stars, smooth, jpg):
        p.mkdir(parents=True, exist_ok=True)
    frames = []
    for k in range(10):
        im = frame(2.5, k, car=(k == 5))
        if k == 0:
            exif = Image.Exif()
            exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
            im.save(stars / f"f{k + 1:02d}.png", exif=exif)
        else:
            im.save(stars / f"f{k + 1:02d}.png")
        frames.append(im)
        frame(0.5, k).save(smooth / f"s{k + 1:02d}.png")
        if k < 3:
            im.save(jpg / f"j{k + 1:02d}.jpg", quality=95)
    frame(2.5, 0).rotate(90, expand=True).save(stars / "portrait.png")
    frame(2.5, 0).resize((300, 200)).save(stars / "small.png")
    (stars / "memo.txt").write_text("撮影のメモ（作り物）\n", encoding="utf-8")
    clean, full = frames[0], frames[0]
    for i, im in enumerate(frames[1:], 1):
        full = ImageChops.lighter(full, im)
        if i != 5:
            clean = ImageChops.lighter(clean, im)
    clean.save(BASE / "expected_clean.png")
    full.save(BASE / "expected_all.png")
    print("作りました:", BASE)


if __name__ == "__main__":
    main()
