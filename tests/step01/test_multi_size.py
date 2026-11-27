# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-7 複数サイズで書き出し）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-multi-size"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("multi-size", ["step01/photo_gps.jpg"])
img = load(src / "photo_gps.jpg")

print("1回目：1080, 640, 320, 2x（拡大は許可しない）")
st = run_proc(PROC, image=img, output_folder=dst, sizes="1080, 640、320 2x", format="png")
check(st == OK, "実行が成功した")
rows = read_report(dst / "gpm-multi-size-report.csv")
for r in rows:
    print("   ", r)
res = {r[0]: r for r in rows[1:]}
sizes = {}
for name in ("photo_gps_1080.png", "photo_gps_640.png", "photo_gps_320.png"):
    e = load(dst / name)
    sizes[name] = (e.get_width(), e.get_height())
    meta = gimp_io.metadata_summary(e)
    e.delete()
    check(not (meta["gps"] or meta["camera"] or meta["datetime"]), f"{name} に撮影場所・カメラ・日時がない")
print("    大きさ:", sizes)
check(sizes == {"photo_gps_1080.png": (1080, 720), "photo_gps_640.png": (640, 427),
                "photo_gps_320.png": (320, 213)}, "長い辺がそれぞれ 1080・640・320px になった")
check(res["2x"][1] == "飛ばした" and not (dst / "photo_gps@2x.png").exists(), "拡大になる 2x は、許可がないので作らなかった")
check((img.get_width(), img.get_height()) == (1200, 800) and len(img.get_layers()) == 1, "開いている画像は変わっていない")

print("2回目：拡大を許可して 2x と 0.5x（WebP）")
st = run_proc(PROC, image=img, output_folder=dst, sizes="2x, 0.5x", format="webp", allow_upscale=True)
check(st == OK, "実行が成功した")
e = load(dst / "photo_gps@2x.webp")
check((e.get_width(), e.get_height()) == (2400, 1600), "2x は 2400x1600")
e.delete()
e = load(dst / "photo_gps@0.5x.webp")
check((e.get_width(), e.get_height()) == (600, 400), "0.5x は 600x400")
e.delete()

print("3回目：同じ指定をもう一度")
run_proc(PROC, image=img, output_folder=dst, sizes="640", format="png")
check((dst / "photo_gps_640 (2).png").exists(), "上書きせず「(2)」をつけた")

print("断る場面")
bad_dst = OUT / "multi-size" / "bad"
bad_dst.mkdir()
for text, why in [("__import__('os').system('echo x')", "式のような指定"),
                  ("99999", "長い辺 99999px の指定"), ("5x", "5倍の指定"), ("1e3", "1e3 という書き方"),
                  (", ".join(str(100 + i) for i in range(11)), "11個のサイズ"), ("", "空の指定")]:
    check(run_proc(PROC, image=img, output_folder=bad_dst, sizes=text, format="png") != OK, f"{why}は断った")
check(list(bad_dst.iterdir()) == [], "断ったときは、1枚も書き出していない（一覧も作らない）")
check(run_proc(PROC, image=img, sizes="640", format="png") != OK, "保存先を選ばなければ断った")
img.delete()
print("GPM-TEST-OK")
