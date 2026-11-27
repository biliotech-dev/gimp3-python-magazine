# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-22 測定ログ）
import os, sys, hashlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *

PROC = "plug-in-gpm-measure-log"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("measure-log")


def run_get(image, folder, paths="all"):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_property("output-folder", Gio.File.new_for_path(str(folder)))
    cfg.set_property("paths", paths)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def add_path(img, name, controlpoints):
    p = Gimp.Path.new(img, name)
    img.insert_path(p, None, 0)
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, controlpoints, False)
    return p


def line(x1, y1, x2, y2):
    return [x1, y1] * 3 + [x2, y2] * 3


img = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 200, 100, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
img.set_resolution(300.0, 300.0)
p1 = add_path(img, "斜めの線", line(10, 90, 110, 30))
p2 = add_path(img, "曲線", [0, 0, 0, 0, 50, 0, 100, 50, 100, 50, 100, 50])
add_path(img, "点だけ", [5, 5] * 3)

print("1回目：すべてのパスを測る（300 dpi）")
st, out = run_get(img, dst)
rows = read_report(out)
for r in rows[1:]:
    print("   ", r[:3], "距離", r[7], "長さ", r[8], "角度", r[9], "mm", r[12], r[13])
by = {r[1]: r for r in rows[1:]}
print("    ファイル:", os.path.basename(out))
check(st == OK and os.path.basename(out).startswith("測定ログ-") and out.endswith(".csv"), "保存先に「測定ログ-…csv」を書いた")
check(rows[0][:3] == ["種類", "名前", "番号"] and set(by) == {"斜めの線", "曲線"}, "点が1つだけのパスは測らず、2本の線を記録した")
a = by["斜めの線"]
check(a[7] == "116.62" and a[9] == "30.96" and a[12] == "9.87", "斜めの線：距離 116.62px、角度 +30.96 度（右上へ）、9.87mm")
c = by["曲線"]
check(float(c[8]) > float(c[7]) and c[7] == "111.80", "曲線：パスに沿った長さ（" + c[8] + "px）は、直線の距離 111.80px より長い")
check(c[9] == "-26.57", "右下へ向かう曲線の角度は -26.57 度。マイナスの数に ' はつけない（数のまま）")
check(a[16] == "300.0", "解像度 300 dpi を一緒に記録した")

print("2回目：選んだパスだけ・選択範囲も・72 dpi")
img.set_selected_paths([p1])
img.select_rectangle(Gimp.ChannelOps.REPLACE, 20, 10, 50, 40)
img.set_resolution(72.0, 72.0)
st, out2 = run_get(img, dst, paths="selected")
rows2 = read_report(out2)
for r in rows2[1:]:
    print("   ", r[:3], "距離", r[7], "幅", r[10], r[11], "mm", r[12], r[14], r[15])
check(st == OK and [r[1] for r in rows2[1:]] == ["斜めの線", ""] and rows2[2][0] == "選択範囲",
      "選んだパスだけと、選択範囲を記録した")
check(rows2[2][10:12] == ["50", "40"] and rows2[2][14:16] == ["17.64", "14.11"], "選択範囲：幅 50px・高さ 40px（72 dpi で 17.64mm・14.11mm）")
check(rows2[1][12] == "41.14", "同じ線でも、72 dpi では 41.14mm（300 dpi の 9.87mm と違う）")

print("3回目：前のログを上書きしない・式を動かさない")
h1 = hashlib.sha256(open(out, "rb").read()).hexdigest()
Gimp.Selection.none(img)
p1.set_name('=HYPERLINK("http://example.invalid","x")')
p2.set_name("＝SUM(1,2)")
st, out3 = run_get(img, dst)
rows3 = read_report(out3)
print("    ファイル:", sorted(os.listdir(dst)))
check(st == OK and out3 not in (out, out2) and hashlib.sha256(open(out, "rb").read()).hexdigest() == h1,
      "同じ名前があるときは (2) などの新しいファイルにし、前のログは変えなかった")
names3 = [r[1] for r in rows3[1:]]
print("    名前の列:", names3)
check("'=HYPERLINK(\"http://example.invalid\",\"x\")" in names3, "= で始まる名前の先頭に ' をつけ、式として動かないようにした")
check("'＝SUM(1,2)" in names3, "全角の ＝ で始まる名前にも ' をつけた")

print("断る場面")
before = sorted(os.listdir(dst))
empty = Gimp.Image.new(50, 50, Gimp.ImageBaseType.RGB)
st, _ = run_get(empty, dst)
check(st != OK and sorted(os.listdir(dst)) == before, "測るものがないときは断り、空のファイルも残さなかった")
link = dst.parent / "link"
os.symlink(dst, link)
st, _ = run_get(img, link)
check(st != OK and sorted(os.listdir(dst)) == before, "リンクのフォルダには書かなかった")
check(len(img.get_layers()) == 1 and len(img.get_paths()) == 3, "画像のレイヤーとパスは、そのまま")
print("GPM-TEST-OK")
