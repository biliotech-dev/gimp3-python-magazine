#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-12（掲示物の分割印刷）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- 作り物の掲示物（3000x2121。A 判と同じ縦横の比の横長）
- 色の違うマス（10 列 × 7 行）と、斜めの線・細い黒い線。紙の境目で絵がずれていないかを見るため
- 大きな数字 1〜4 を四隅の近くに置く（貼る向きを間違えたときに気づけるように）

使い方:
    python3 tests/fixtures/make_tile_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "tile" / "poster.png"
COLORS = [(255, 205, 210), (200, 230, 201), (187, 222, 251), (255, 249, 196), (225, 190, 231)]


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    W, H = 3000, 2121
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    cw, ch = W / 10, H / 7
    for r in range(7):
        for c in range(10):
            d.rectangle([c * cw, r * ch, (c + 1) * cw, (r + 1) * ch], fill=COLORS[(r * 3 + c) % 5])
    for i in range(11):
        d.line([(i * cw, 0), (i * cw, H)], fill=(0, 0, 0), width=3)
    for i in range(8):
        d.line([(0, i * ch), (W, i * ch)], fill=(0, 0, 0), width=3)
    d.line([(0, 0), (W, H)], fill=(40, 40, 160), width=8)
    d.line([(0, H), (W, 0)], fill=(160, 40, 40), width=8)
    d.ellipse([W / 2 - 500, H / 2 - 500, W / 2 + 500, H / 2 + 500], outline=(30, 30, 30), width=12)
    for n, (x, y) in enumerate([(150, 120), (W - 450, 120), (150, H - 520), (W - 450, H - 520)], 1):
        d.rectangle([x, y, x + 300, y + 400], fill=(255, 255, 255), outline=(0, 0, 0), width=6)
        d.text((x + 110, y + 150), str(n), fill=(0, 0, 0), font_size=120)
    im.save(OUT, optimize=True)
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
