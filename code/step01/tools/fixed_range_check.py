#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ1-23 の失敗4：決まった範囲（色相 0〜50 度・彩度 0.23〜0.68）に、3つの色が入るかを確かめる。

GIMP の外で、Python の標準ライブラリだけで動く。ファイルもネットも使わない。
決まった範囲は、写真や光によって外れることを見せるためのもので、プラグインでは使わない。
"""
import colorsys

for c in ("#F3D9C8", "#E0AC69", "#8D5524"):
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    inside = 0 <= h * 360 <= 50 and 0.23 <= s <= 0.68
    print(c, f"色相 {h * 360:.0f} 度", f"彩度 {s:.2f}", "範囲の中" if inside else "範囲の外")
