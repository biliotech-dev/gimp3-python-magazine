#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-15（額装プレビュー）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- photo.png：作り物の横長の写真（3600x2700、4:3）。空・山・湖の色の帯と、真ん中の白い丸。
  外側の 40px に赤い線（写真のふち。マットに隠れるかを見る目印）
- pano.png：作り物のパノラマ（2400x800、3:1）
- small.png：小さな写真（800x600）
- 作り物の位置情報（Exif の GPS）を photo.png につける（書き出しで消えるかを見る）。実在の場所ではない

使い方:
    python3 tests/fixtures/make_matframe_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "matframe"
GPS_IFD = 0x8825


def scene(w, h, ring=0):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        if y < h * 0.55:                                    # 空
            v = 150 + int(80 * y / (h * 0.55))
            col = (v - 60, v - 20, 240)
        elif y < h * 0.7:                                   # 山
            col = (70, 110, 80)
        else:                                               # 湖
            col = (40, 90, 150)
        d.line([(0, y), (w - 1, y)], fill=col)
    r = min(w, h) // 8
    d.ellipse([w // 2 - r, h // 3 - r, w // 2 + r, h // 3 + r], fill=(255, 250, 235))
    if ring:
        d.rectangle([0, 0, w - 1, h - 1], outline=(230, 20, 20), width=ring)
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
    scene(3600, 2700, ring=40).save(OUT / "photo.png", exif=exif)
    scene(2400, 800).save(OUT / "pano.png")
    scene(800, 600).save(OUT / "small.png")
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
