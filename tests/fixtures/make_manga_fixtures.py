#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-14（漫画の原稿の 2 階調チェック）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

作り物の原稿（1200x1700）を 4 ページと、調べないファイルを作る。絵も文字も作り物。
- p01.png：白と黒だけ（1 ビット）。枠線・吹き出し・45 度の網点。600dpi
- p02.png：グレースケール。ふちがぼけた吹き出しの線（アンチエイリアス）と、グレーで塗った四角。600dpi
- p03.png：RGB。白と黒だけの絵に、赤い小さな印が 1 つ。350dpi
- p04.png：グレースケール保存だが、値は 0 と 255 だけ。600dpi
- p05.jpg：白と黒だけの絵を JPEG にしたもの（調べずに飛ばす）
- p06.png：途中で切れた PNG（読めない）

使い方:
    python3 tests/fixtures/make_manga_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent / "step02" / "manga"
W, H = 1200, 1700


def page():
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    d.rectangle([60, 60, W - 61, 800], outline=0, width=8)        # コマ 1
    d.rectangle([60, 860, W - 61, H - 61], outline=0, width=8)    # コマ 2
    for y in range(120, 400, 12):                                 # 45 度の網点（白と黒だけ）
        for x in range(120 + (y // 12 % 2) * 6, 700, 12):
            d.rectangle([x, y, x + 3, y + 3], fill=0)
    return im, d


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    im, d = page()
    d.ellipse([750, 150, 1050, 400], outline=0, width=6)
    im.convert("1", dither=Image.Dither.NONE).save(OUT / "p01.png", dpi=(600, 600))

    im, d = page()
    bubble = Image.new("L", (W, H), 255)
    ImageDraw.Draw(bubble).ellipse([750, 150, 1050, 400], outline=0, width=6)
    bubble = bubble.filter(ImageFilter.GaussianBlur(1.5))          # ふちがぼけた線
    im = Image.composite(im, bubble, im.point(lambda v: 255 if v == 0 else 0))
    ImageDraw.Draw(im).rectangle([200, 1000, 500, 1200], fill=128)  # グレーで塗った四角
    im.save(OUT / "p02.png", dpi=(600, 600))

    im, d = page()
    d.ellipse([750, 150, 1050, 400], outline=0, width=6)
    rgb = im.convert("RGB")
    ImageDraw.Draw(rgb).rectangle([900, 1300, 915, 1315], fill=(220, 30, 30))   # 赤い印
    rgb.save(OUT / "p03.png", dpi=(350, 350))

    im, d = page()
    d.ellipse([750, 150, 1050, 400], outline=0, width=6)
    im.save(OUT / "p04.png", dpi=(600, 600))
    im.convert("RGB").save(OUT / "p05.jpg", quality=90)

    data = (OUT / "p04.png").read_bytes()
    (OUT / "p06.png").write_bytes(data[:len(data) // 3])
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
