#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-13（カルーセル分割）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- 作り物の横長の画像（4800x1500）：上から下へ明るくなる空、横へ色が変わる丘、全体を横切る斜めの白い線
- 黒い看板（x 2250〜2550）。4 枚に分けると、2 枚めと 3 枚めの切れ目（x 2400）がまたぐ位置
- 作り物の位置情報（Exif の GPS）つき。実在の場所ではない

使い方:
    python3 tests/fixtures/make_carousel_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "carousel" / "pano.jpg"
GPS_IFD = 0x8825


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    W, H = 4800, 1500
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(900):                                           # 空
        v = 120 + y * 100 // 900
        d.line([(0, y), (W - 1, y)], fill=(v, v + 40, 235))
    for x in range(W):                                             # 丘（横へ色が変わる）
        r = 40 + x * 160 // W
        d.line([(x, 900), (x, H - 1)], fill=(r, 150, 80))
    d.line([(0, 1400), (W - 1, 200)], fill=(255, 255, 255), width=12)   # 斜めの白い線
    d.rectangle([2250, 600, 2550, 860], fill=(20, 20, 20))          # 看板
    d.rectangle([2280, 700, 2520, 760], fill=(250, 220, 60))
    exif = Image.Exif()
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
    im.save(OUT, quality=92, exif=exif)
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
