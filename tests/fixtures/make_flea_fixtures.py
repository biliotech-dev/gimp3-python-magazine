#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-11（フリマ出品画像セット）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- 作り物の商品写真（1200x900）：灰色の台の上の、横長の白い箱。右上に、こげ茶の短い傷
- 作り物の位置情報（Exif の GPS）と撮影日つき。実在の商品・場所ではない

使い方:
    python3 tests/fixtures/make_flea_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "flea" / "box.jpg"
EXIF_IFD, GPS_IFD = 0x8769, 0x8825


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (1200, 900), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for y in range(900):                                   # 上が少し明るい台
        g = 200 - y // 30
        d.line([(0, y), (1199, y)], fill=(g, g, g + 4))
    d.rounded_rectangle([60, 260, 1140, 700], 24, fill=(236, 236, 234))     # 白い箱（左右いっぱい）
    d.rectangle([60, 260, 1140, 320], fill=(246, 246, 244))                # ふたの明るい面
    d.line([(820, 380), (868, 404)], fill=(110, 80, 60), width=4)          # 傷
    d.line([(830, 396), (850, 404)], fill=(140, 110, 90), width=2)
    exif = Image.Exif()
    exif[271] = "ExampleCam"
    exif[EXIF_IFD] = {0x9003: "2026:11:10 15:00:00"}
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
    im.save(OUT, quality=92, exif=exif)
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
