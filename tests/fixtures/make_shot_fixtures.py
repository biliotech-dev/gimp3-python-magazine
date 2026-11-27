#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-10（おしゃれスクショ）の見本を作り直す（パソコン側・開発用。Pillow が必要）。

- 作り物のアプリの画面（640x400）。上の青い帯・左の灰色の欄・文字の代わりの灰色の線
- 実在のアプリ・人の名前・メールアドレスは入れない

使い方:
    python3 tests/fixtures/make_shot_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "step02" / "shot" / "app.png"


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (640, 400), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 639, 47], fill=(52, 101, 164))
    d.text((16, 16), "Sample Notes", fill=(255, 255, 255))
    d.rectangle([0, 48, 159, 399], fill=(236, 238, 241))
    for i in range(6):
        d.rounded_rectangle([16, 72 + i * 36, 140, 92 + i * 36], 4, fill=(205, 210, 218))
    for i in range(8):
        d.rectangle([184, 76 + i * 36, 184 + (420 if i % 3 else 300), 88 + i * 36], fill=(190, 190, 190))
    im.save(OUT)
    print("作りました:", OUT)


if __name__ == "__main__":
    main()
