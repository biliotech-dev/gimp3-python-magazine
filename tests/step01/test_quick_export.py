# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-6 クイック書き出し）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PNG, JPEG, WEBP = ("plug-in-gpm-quick-export-png", "plug-in-gpm-quick-export-jpeg",
                   "plug-in-gpm-quick-export-webp")
SETTINGS = "plug-in-gpm-quick-export"
src, dst = fresh_dirs("quick-export", ["step01/photo_gps.jpg", "step01/alpha.png"])
before = digest_dir(src)
OK = Gimp.PDBStatusType.SUCCESS

print("1回目：ワンクリックで PNG")
img = load(src / "photo_gps.jpg")
layers_before = [(l.get_name(), l.get_width(), l.get_height()) for l in img.get_layers()]
check(run_proc(PNG, image=img) == OK, "実行が成功した")
out_dir = src / "gpm-export"
check(sorted(p.name for p in out_dir.iterdir()) == ["photo_gps.png"], "元の写真の隣の gpm-export に photo_gps.png を保存した")
check([(l.get_name(), l.get_width(), l.get_height()) for l in img.get_layers()] == layers_before, "開いている画像は変わっていない")
e = load(out_dir / "photo_gps.png")
check((e.get_width(), e.get_height()) == (1200, 800), "元の大きさのまま（1200x800）")
s = gimp_io.metadata_summary(e)
check(not any(s[k] for k in ("gps", "camera", "datetime", "thumbnail")), "撮影場所・カメラ・日時を書き出していない")
raw = (out_dir / "photo_gps.png").read_bytes()
check(not any(b in raw for b in (b"eXIf", b"XML:com.adobe.xmp", b"ExampleCam")), "ファイルの中にも EXIF・XMP の塊がない")
e.delete()

print("2回目：同じ操作をもう一度")
check(run_proc(PNG, image=img) == OK, "実行が成功した")
check(sorted(p.name for p in out_dir.iterdir()) == ["photo_gps (2).png", "photo_gps.png"], "上書きせず「(2)」をつけた")
check(run_proc(WEBP, image=img) == OK and (out_dir / "photo_gps.webp").exists(), "WebP でも書き出せた")
img.delete()

print("透明のある PNG を JPEG で")
a = load(src / "alpha.png")
check(run_proc(JPEG, image=a) == OK, "実行が成功した")
j = load(out_dir / "alpha.jpg")
px = j.get_layers()[0].get_pixel(2, 2).get_rgba()
check(min(px[0], px[1], px[2]) > 0.95, "透明だった所は白になった")
j.delete(); a.delete()
check(digest_dir(src) == before, "元のファイルは1バイトも変わっていない")

print("断る場面")
u = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
l = Gimp.Layer.new(u, "背景", 200, 100, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
u.insert_layer(l, None, 0); l.fill(Gimp.FillType.WHITE)
check(run_proc(PNG, image=u) != OK, "まだ保存していない画像は、ワンクリックでは書き出さない")

link_src, link_dst = fresh_dirs("quick-export-link", ["step01/portrait.png"])
os.symlink(link_dst, link_src / "gpm-export")
p = load(link_src / "portrait.png")
check(run_proc(PNG, image=p) != OK, "gpm-export がリンクなら断った")
check(list(link_dst.iterdir()) == [], "リンクの先には何も書いていない")
p.delete()
file_src, _ = fresh_dirs("quick-export-file", ["step01/portrait.png"])
(file_src / "gpm-export").write_text("not a folder")
p = load(file_src / "portrait.png")
check(run_proc(PNG, image=p) != OK, "gpm-export という名前のファイルがあれば断った")
p.delete()

print("設定つきのクイック書き出し")
check(run_proc(SETTINGS, image=u, output_folder=dst, format="jpeg", long_edge=120, quality=80) == OK,
      "保存先を選べば、まだ保存していない画像も書き出せた")
check(sorted(p.name for p in dst.iterdir()) == ["untitled.jpg"], "名前は untitled.jpg")
t = load(dst / "untitled.jpg")
check((t.get_width(), t.get_height()) == (120, 60), "長い辺を 120px にした（120x60）")
t.delete()
check(run_proc(SETTINGS, image=u, format="png") != OK, "保存先を選ばなければ断った")
u.delete()

big = Gimp.Image.new(30001, 10, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "背景", 30001, 10, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
n = len(list(dst.iterdir()))
check(run_proc(SETTINGS, image=big, output_folder=dst, format="png") != OK, "一辺30000pxを超える画像は書き出さない")
check(len(list(dst.iterdir())) == n, "失敗したときに空のファイルを残していない")
big.delete()
print("GPM-TEST-OK")
