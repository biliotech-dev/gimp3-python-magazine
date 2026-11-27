# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-1 画像プロセッサー）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-image-processor"
FIX = ["step01/photo_gps.jpg", "step01/portrait.png", "step01/square.webp", "step01/alpha.png",
       "step01/indexed.gif", "step01/anim.gif", "step01/bomb.png", "step01/not_image.jpg", "step01/rotated.jpg"]
src, dst = fresh_dirs("image-processor", FIX)
# わざと意地悪な入力：式に見えるファイル名、フォルダの外を指すリンク
shutil.copy2(src / "portrait.png", src / "=HYPERLINK(1).png")
os.symlink("/etc/hostname", src / "link.png")
before = digest_dir(src)

print("1回目：JPEG・長い辺 640")
st = run_proc(PROC, input_folder=src, output_folder=dst, format="jpeg", long_edge=640, quality=85)
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
check(digest_dir(src) == before, "元の画像は1バイトも変わっていない")
rows = read_report(dst / "gpm-image-processor-report.csv")
result = {r[0]: r for r in rows[1:]}
for r in rows:
    print("   ", r)
check(result["photo_gps.jpg"][1] == "OK" and result["photo_gps.jpg"][4] == "640x427", "横長の写真が 640x427 になった")
check(result["portrait.png"][4] == "427x640", "縦長が 427x640 になった")
check(result["square.webp"][4] == "500x500", "小さい画像は拡大されない（500x500 のまま）")
check(result["bomb.png"][1] == "NG" and "上限" in result["bomb.png"][2], "4万×4万の画像は開く前に断った")
check(result["not_image.jpg"][1] == "NG", "画像でないファイルは失敗として記録された")
check(result["anim.gif"][1] == "NG", "アニメーションGIFは対象外として記録された")
check(result["link.png"][1] == "飛ばした", "リンクは飛ばした")
check(rows[1:] and any(r[0] == "'=HYPERLINK(1).png" for r in rows), "式に見えるファイル名は ' をつけて書いた")
check(result["rotated.jpg"][4] == "480x640", "向きの情報つきの写真は、縦に回してから縮めた（480x640）")
r = load(dst / "rotated.jpg")
px = r.get_layers()[0].get_pixel(470, 100).get_rgba()
check(px[0] > 0.6 and px[1] < 0.4, "赤い帯が、回したあとの正しい位置（右上）にある")
r.delete()
out = load(dst / "photo_gps.jpg")
s = gimp_io.metadata_summary(out)
check(not s["gps"] and not s["camera"] and not s["datetime"], "書き出した写真に、撮影場所・カメラ・日時が残っていない")
check((out.get_width(), out.get_height()) == (640, 427), "開き直しても 640x427")
out.delete()
a = load(dst / "alpha.jpg")
check(not a.get_layers()[0].has_alpha(), "透明な PNG は、JPEG では透明なしになった")
a.delete()

print("2回目：同じ保存先にもう一度")
st = run_proc(PROC, input_folder=src, output_folder=dst, format="webp", long_edge=0, quality=80)
st = run_proc(PROC, input_folder=src, output_folder=dst, format="jpeg", long_edge=640, quality=85)
check((dst / "photo_gps (2).jpg").exists(), "同じ名前があるときは「(2)」をつけ、上書きしなかった")
check((dst / "gpm-image-processor-report (2).csv").exists(), "結果の一覧も上書きしなかった")

print("3回目：入力と保存先が同じ")
st = run_proc(PROC, input_folder=src, output_folder=src, format="png", long_edge=100, quality=85)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "入力と保存先が同じなら、何もせずに止まった")
check(digest_dir(src) == before, "元のフォルダは変わっていない")
print("GPM-TEST-OK")
