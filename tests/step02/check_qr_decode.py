#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
"""ステップ2-7 で GIMP が書き出した QR コードの PNG を、2 つの読み取りライブラリで読む（開発用）。

GIMP の中のテストは、読み取りまではしない（GIMP に読み取りの部品がないため）。
この確認は、GIMP の外の使い捨ての仮想環境で動かす。プラグインにも配布物にも、これらのライブラリは入れない。

    python3 -m venv /tmp/qrv/venv
    /tmp/qrv/venv/bin/pip install zxing-cpp opencv-python-headless
    GPM_SAVE_IMAGES=/tmp/qr_imgs python3 tests/run_batch_test.py <gimp> tests/step02/test_qrcode.py code/step02/gpm-qrcode
    /tmp/qrv/venv/bin/python tests/step02/check_qr_decode.py /tmp/qr_imgs

読めた・読めなかったは、このライブラリでの結果です。スマートフォンのアプリで読めることの保証ではありません。
"""
import sys
from pathlib import Path

import cv2
import zxingcpp


def main(folder):
    for p in sorted(Path(folder).glob("qr-*.png")):
        a = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        z = zxingcpp.read_barcodes(a)
        zt = z[0].text if z else ""
        ct = cv2.QRCodeDetector().detectAndDecode(a)[0]
        show = lambda t: f"「{t}」" if t else "読めない"
        print(f"{p.name}（{a.shape[1]}x{a.shape[0]}）：zxing-cpp {show(zt)}／OpenCV {show(ct)}")
    print(f"OpenCV {cv2.__version__}")


if __name__ == "__main__":
    main(sys.argv[1])
