# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-5 PDFプレゼンテーション）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *

PROC = "plug-in-gpm-pdf-presentation"
src, dst = fresh_dirs("pdf", ["step01/photo_gps.jpg", "step01/portrait.png", "step01/square.webp",
                              "step01/rotated.jpg", "step01/not_image.jpg"])
shutil.copy2(src / "square.webp", src / "img2.webp")
shutil.copy2(src / "square.webp", src / "img10.webp")
before = digest_dir(src)
st = run_proc(PROC, input_folder=src, output_folder=dst, pdf_name="../../発表資料", long_edge=1200, page_size="a4")
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
rows = read_report(dst / "gpm-pdf-report.csv")
for r in rows:
    print("   ", r)
pdf = dst / "発表資料.pdf"
check(pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-", "「../../」は取り除かれ、保存先の中に PDF ができた")
check(not (OUT / "発表資料.pdf").exists(), "保存先の外には作らなかった")
names = [r[0] for r in rows[1:] if r[1] == "OK"]
check(names.index("img2.webp") < names.index("img10.webp"), "img2 が img10 より前（名前の数字の順）")
check({r[0]: r for r in rows[1:]}["not_image.jpg"][1] == "NG", "画像でないファイルは入れなかった")
data = pdf.read_bytes()
check(b"GPS" not in data and b"ExampleCam" not in data, "PDF の中に、カメラ名や GPS の文字がない")
check(digest_dir(src) == before, "元の画像は変わっていない")
print("GPM-TEST-OK")
