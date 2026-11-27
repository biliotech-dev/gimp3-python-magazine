# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-2 EXIF・GPSの確認と削除）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-metadata-check"
src, dst = fresh_dirs("metadata-check", ["step01/photo_gps.jpg", "step01/gps_altitude_only.jpg",
                                         "step01/portrait.png",
                                         "step01/rotated.jpg", "step01/bomb.png"])
before = digest_dir(src)

print("1回目：確認だけ")
st = run_proc(PROC, input_folder=src, output_folder=dst, mode="check")
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
rows = read_report(dst / "gpm-metadata-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
check(res["photo_gps.jpg"][2] == "あり", "GPS つきの写真を「撮影場所あり」と判定した")
check(res["photo_gps.jpg"][4] == "あり" and res["photo_gps.jpg"][6] == "あり", "カメラと撮影日時も「あり」")
check(res["gps_altitude_only.jpg"][2] == "あり", "緯度・経度がなく高度だけの写真も「撮影場所あり」と判定した")
check(res["portrait.png"][2] == "なし", "情報のない PNG は「なし」")
text = (dst / "gpm-metadata-report.csv").read_text(encoding="utf-8-sig")
# 見本の座標は作り物（N 0°0'12.34" E 0°0'56.78"、高度 123m）。その数字を探す
check(not any(n in text for n in ("12.34", "56.78", "123")), "一覧に緯度・経度・高度の数字を書き写していない")
check(res["bomb.png"][1] == "NG", "巨大な画像は開かずに断った")
check(sorted(p.name for p in dst.iterdir()) == ["gpm-metadata-report.csv"], "確認だけのときは、画像を保存しない")

print("2回目：消して保存")
st = run_proc(PROC, input_folder=src, output_folder=dst, mode="clean")
check(st == Gimp.PDBStatusType.SUCCESS, "実行が成功した")
check(digest_dir(src) == before, "元の写真は1バイトも変わっていない")
rows = read_report(dst / "gpm-metadata-report (2).csv")
for r in rows:
    print("   ", r)
cleaned = dst / "photo_gps_clean.jpg"
check(cleaned.exists(), "消したコピーを _clean の名前で保存した")
alt = load(dst / "gps_altitude_only_clean.jpg")
check(not gimp_io.metadata_summary(alt)["gps"], "高度だけの写真からも GPS の欄を消した")
alt.delete()
img = load(cleaned)
s = gimp_io.metadata_summary(img)
check(not any(s[k] for k in ("gps", "camera", "datetime", "thumbnail", "owner_serial")), "コピーには撮影場所・カメラ・日時・縮小画像が残っていない")
img.delete()
r = load(dst / "rotated_clean.jpg")
check((r.get_width(), r.get_height()) == (600, 800), "向きの情報を消しても、写真は縦のまま（600x800）")
r.delete()
print("GPM-TEST-OK")
