# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""メタデータのタグ名から「撮影場所の情報があるか」を決める（GIMP なしで動く・テストできる）。

値（緯度・経度など）は見ない。タグの名前だけで判断する。
"""
from typing import Iterable

# GExiv2 のタグ名。GPS の欄（GPS IFD）の中身は、すべて Exif.GPSInfo. で始まる。
# Exif.Image.GPSTag は、GPS の欄がどこにあるかを指す印。
_GPS_EXIF_PREFIX = "Exif.GPSInfo."
_GPS_POINTER = "Exif.Image.GPSTag"


def has_gps(exif_tags: Iterable[str], xmp_tags: Iterable[str] = ()) -> bool:
    """GPS の欄に何か1つでもあれば True（緯度・経度がなくても、高度や時刻だけでも）。

    安全側に倒す：位置を持たない GPSVersionID だけでも「あり」と判定する。
    """
    for t in exif_tags:
        if t.startswith(_GPS_EXIF_PREFIX) or t == _GPS_POINTER:
            return True
    for t in xmp_tags:
        # 例: Xmp.exif.GPSLatitude, Xmp.exif.GPSAltitude
        if "GPS" in t.split(".")[-1]:
            return True
    return False
