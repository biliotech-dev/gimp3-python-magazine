#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-17（ファビコン一式）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- bold.png：作り物のロゴ（1024x1024、まわりは透明）。オレンジの丸に、太い白の横棒
- thin.png：細い線（3px）だけで描いたロゴ（1024x1024、透明）。16px で消えるかを見る
- black.png：黒い太い丸（1024x1024、透明）。暗いタブで見えるかを見る
- badge.png：角まで塗った四角いロゴ（1024x1024）。マスカブルで角が欠けるかを見る
- banner.png：横長の画像（1600x900、透明なし）。作り物の位置情報（Exif の GPS）つき。実在の場所ではない
- small.png：小さなロゴ（200x200）／tiny.png：小さすぎるロゴ（40x40）

使い方:
    python3 tests/fixtures/make_favicon_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "favicon"
GPS_IFD = 0x8825
ORANGE = (240, 140, 0, 255)


def bold(size):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = size * 440 // 1024
    c = size // 2
    d.ellipse([c - r, c - r, c + r, c + r], fill=ORANGE)
    d.rectangle([c - r * 6 // 10, c - r // 6, c + r * 6 // 10, c + r // 6], fill=(255, 255, 255, 255))
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bold(1024).save(OUT / "bold.png")
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([112, 112, 912, 912], outline=(0, 0, 0, 255), width=3)
    d.line([(512, 200), (512, 824)], fill=(0, 0, 0, 255), width=3)
    d.line([(200, 512), (824, 512)], fill=(0, 0, 0, 255), width=3)
    im.save(OUT / "thin.png")
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([72, 72, 952, 952], fill=(0, 0, 0, 255))
    im.save(OUT / "black.png")
    im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([32, 32, 992, 992], radius=60, fill=ORANGE)
    d.rectangle([260, 440, 764, 584], fill=(255, 255, 255, 255))
    im.save(OUT / "badge.png")
    im = Image.new("RGB", (1600, 900), (40, 90, 150))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1599, 500], fill=(150, 190, 240))
    d.ellipse([650, 300, 950, 600], fill=ORANGE[:3])
    exif = Image.Exif()
    exif[GPS_IFD] = {1: "N", 2: (0.0, 0.0, 12.34), 3: "E", 4: (0.0, 0.0, 56.78)}   # 作り物の座標
    im.save(OUT / "banner.png", exif=exif)
    bold(200).save(OUT / "small.png")
    bold(40).save(OUT / "tiny.png")
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
