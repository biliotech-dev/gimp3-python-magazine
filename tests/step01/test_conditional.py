# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-3 条件付きアクション）
import os, sys, json
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *

PROC = "plug-in-gpm-conditional"
src, dst = fresh_dirs("conditional", ["step01/photo_gps.jpg", "step01/portrait.png", "step01/square.webp",
                                      "step01/rotated.jpg", "step01/anim.gif"])
before = digest_dir(src)

print("1回目：向きで分ける")
st = run_proc(PROC, input_folder=src, output_folder=dst, preset="orientation")
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
rows = read_report(dst / "gpm-conditional-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
check(res["photo_gps.jpg"][2] == "photo_gps_yoko.jpg" and res["photo_gps.jpg"][3] == "横長", "横長は「横長」のルールで _yoko になった")
check(res["portrait.png"][2] == "portrait_tate.jpg" and res["portrait.png"][5] == "600x900", "縦長は「縦長」のルール（1080x1350 の枠。小さいので拡大しない）")
check(res["rotated.jpg"][3] == "縦長", "向きの情報つきの写真は、回したあとの向き（縦長）で判定した")
check(res["square.webp"][3] == "正方形", "正方形は「正方形」のルール")
check(res["anim.gif"][1] == "NG" or res["anim.gif"][1] == "ルールで飛ばした", "アニメーションGIFは保存しなかった")
check(digest_dir(src) == before, "元の画像は変わっていない")

print("2回目：正方形にそろえる")
d2 = dst / "pad"; d2.mkdir()
st = run_proc(PROC, input_folder=src, output_folder=d2, preset="square-pad")
img = load(d2 / "portrait_1080.jpg")
check((img.get_width(), img.get_height()) == (1080, 1080), "縦長の画像が、白い余白つきの 1080x1080 になった")
px = img.get_layers()[0].get_pixel(5, 540).get_rgba()
check(px[0] > 0.95 and px[1] > 0.95 and px[2] > 0.95, "余白は白")
img.delete()

print("3回目：自分のレシピ（決まりに合わない JSON）")
bad = OUT / "bad.json"
bad.write_text(json.dumps({"version": 1, "default": {"format": "jpeg", "command": "rm -rf ~"}}), encoding="utf-8")
d3 = dst / "bad"; d3.mkdir()
st = run_proc(PROC, input_folder=src, output_folder=d3, preset="custom", recipe_file=bad)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "知らない項目（command）があるレシピは、何もせずに止まった")
check(list(d3.iterdir()) == [], "保存先には何も作らなかった")

print("4回目：自分のレシピ（正しい JSON）")
good = OUT / "good.json"
good.write_text(json.dumps({"version": 1, "rules": [{"name": "PNGだけ", "when": {"formats": ["png"]}, "do": {"format": "png", "long_edge": 300}}], "default": {"skip": True}}), encoding="utf-8")
d4 = dst / "good"; d4.mkdir()
st = run_proc(PROC, input_folder=src, output_folder=d4, preset="custom", recipe_file=good)
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
check(sorted(p.name for p in d4.iterdir()) == ["gpm-conditional-report.csv", "portrait.png"], "PNG だけが保存され、ほかはルールで飛ばした")
print("GPM-TEST-OK")
