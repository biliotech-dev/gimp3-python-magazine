# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-4 コンタクトシート）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-contact-sheet"
src, dst = fresh_dirs("contact-sheet", ["step01/photo_gps.jpg", "step01/portrait.png", "step01/square.webp",
                                        "step01/alpha.png", "step01/indexed.gif", "step01/rotated.jpg",
                                        "step01/bomb.png"])
shutil.copy2(src / "portrait.png", src / "とても長い名前の画像ファイル_2026年11月_撮影分_その1.png")
before = digest_dir(src)
st = run_proc(PROC, input_folder=src, output_folder=dst, columns=4, cell_size=200, per_page=4, labels=True, format="png")
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
rows = read_report(dst / "gpm-contact-sheet-report.csv")
for r in rows:
    print("   ", r)
sheets = sorted(p.name for p in dst.glob("contact-sheet-*.png"))
check(sheets == ["contact-sheet-01.png", "contact-sheet-02.png"], "開ける7枚を4枚ずつ、2枚のシートに分けた（巨大な画像でマスを空けない）")
img = load(dst / "contact-sheet-01.png")
check((img.get_width(), img.get_height()) == (32 * 2 + 4 * 200 + 3 * 16, 32 * 2 + 200 + 28), "シートの大きさが計算どおり（912x292）")
check(not gimp_io.metadata_summary(img)["gps"], "シートに撮影場所の情報はない")
img.delete()
check({r[0]: r for r in rows[1:]}["bomb.png"][1] == "NG", "巨大な画像は開かずに断った")
check(digest_dir(src) == before, "元の画像は変わっていない")
print("GPM-TEST-OK")
