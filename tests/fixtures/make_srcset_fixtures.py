#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-18（srcset・picture）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- photo.png：作り物の横長の写真（2000x1250）。空・山・湖の色の帯と、白い丸。
  作り物の位置情報（Exif の GPS）つき（書き出しで消えるかを見る）。実在の場所ではない
- small.png：小さな写真（900x600）

使い方:
    python3 tests/fixtures/make_srcset_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "srcset"
GPS_IFD = 0x8825


def scene(w, h):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        if y < h * 0.55:
            v = 150 + int(80 * y / (h * 0.55))
            col = (v - 60, v - 20, 240)
        elif y < h * 0.7:
            col = (70, 110, 80)
        else:
            col = (40, 90, 150)
        d.line([(0, y), (w - 1, y)], fill=col)
    r = min(w, h) // 8
    d.ellipse([w // 2 - r, h // 3 - r, w // 2 + r, h // 3 + r], fill=(255, 250, 235))
    for x in range(0, w, max(8, w // 100)):                 # 細かい縦の線（縮めたときの違いを見る目印）
        d.line([(x, int(h * 0.72)), (x, h - 1)], fill=(30, 70, 120), width=1)
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
    scene(2000, 1250).save(OUT / "photo.png", exif=exif)
    scene(900, 600).save(OUT / "small.png")
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
