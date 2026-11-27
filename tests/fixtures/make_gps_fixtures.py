#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-2 の見本写真（GPS つき）を作り直す（パソコン側・開発用。Pillow が必要）。

座標は、実在の場所を指さない「作り物」にしています。
- 緯度 N 0°0'12.34"、経度 E 0°0'56.78"（緯度0度・経度0度の近く。ギニア湾の海の上）
- 12.34 / 56.78 という並びは、テストで「一覧に数字を書き写していないか」を探す目印にも使う

使い方:
    python3 tests/fixtures/make_gps_fixtures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent / "step01"
GPS_IFD = 0x8825
FAKE_LAT = (0.0, 0.0, 12.34)
FAKE_LON = (0.0, 0.0, 56.78)


def base_image(size):
    """空・夕日・草原のような3色の絵（中身に意味はない）。"""
    w, h = size
    im = Image.new("RGB", size, (236, 240, 251))
    d = ImageDraw.Draw(im)
    d.rectangle([0, h * 2 // 3, w, h], fill=(90, 121, 90))
    d.ellipse([w // 2 - 120, h // 2 - 120, w // 2 + 120, h // 2 + 120], fill=(241, 140, 60))
    return im


def camera_exif():
    exif = Image.Exif()
    exif[271] = "ExampleCam"        # Make
    exif[272] = "EX-1"              # Model
    exif[306] = "2026:11:01 10:00:00"  # DateTime
    return exif


def main():
    HERE.mkdir(parents=True, exist_ok=True)

    # 1) 緯度・経度つき（作り物の座標）
    exif = camera_exif()
    exif[GPS_IFD] = {1: "N", 2: FAKE_LAT, 3: "E", 4: FAKE_LON}
    base_image((1200, 800)).save(HERE / "photo_gps.jpg", quality=90, exif=exif)

    # 2) 高度だけ（緯度・経度はない）。GPS の欄があれば「あり」と出すかを確かめる
    exif = camera_exif()
    exif[GPS_IFD] = {5: 0, 6: 123.0}  # GPSAltitudeRef=海面より上, GPSAltitude=123m
    base_image((640, 480)).save(HERE / "gps_altitude_only.jpg", quality=90, exif=exif)
    print("作りました:", HERE / "photo_gps.jpg", HERE / "gps_altitude_only.jpg")


if __name__ == "__main__":
    main()
