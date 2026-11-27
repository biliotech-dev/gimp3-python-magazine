# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-10 格子投稿に分ける）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io

PROC = "plug-in-gpm-grid-split"
OK = Gimp.PDBStatusType.SUCCESS
RECIPES = REPO / "code" / "step01" / "gpm-grid-split" / "recipes"
src, dst = fresh_dirs("grid-split", ["step01/photo_gps.jpg", "step01/rotated.jpg"])

# 900x1200（3:4）を、300x400 の 9 マスに色分けした絵を作る
COLORS = [["#E53935", "#FB8C00", "#FDD835"], ["#43A047", "#00ACC1", "#1E88E5"],
          ["#8E24AA", "#6D4C41", "#212121"]]
img = Gimp.Image.new(900, 1200, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 900, 1200, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
for r in range(3):
    for c in range(3):
        gimp_io.add_rect_layer(img, None, f"r{r + 1}c{c + 1}", c * 300, r * 400, 300, 400, COLORS[r][c])
img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(src / "art.png")), None)
img.delete()


def rgb_at(path, x, y):
    e = load(path)
    v = e.get_layers()[0].get_pixel(x, y).get_rgba()
    size = (e.get_width(), e.get_height())
    meta = gimp_io.metadata_summary(e)
    e.delete()
    return tuple(round(to_srgb(t) * 255) for t in v[:3]), size, meta


def to_srgb(v):
    """get_rgba() は「光の量に比例した値（リニア）」で返すので、ふだんの sRGB の値に直す。"""
    v = min(max(v, 0.0), 1.0)
    return v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def near(a, b, tol=12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


art = load(src / "art.png")
print("1回目：縦長 3:4・3行・PNG")
st = run_proc(PROC, image=art, output_folder=dst, grid="3x4", rows=3, fit="crop", format="png")
check(st == OK, "実行が成功した")
rows = read_report(dst / "gpm-grid-split-report.csv")
for r in rows:
    print("   ", r)
names = sorted(p.name for p in dst.glob("art_post-*.png"))
check(len(names) == 9, "9枚を書き出した")
check(rows[1][2] == "art_post-01_r3c3.png" and rows[9][2] == "art_post-09_r1c1.png",
      "右下のマスが 01、左上のマスが 09")
check(any("拡大" in r[2] for r in rows), "元が小さいので、拡大したことを一覧に書いた")
good = True
for no, r, c in [(1, 3, 3), (5, 2, 2), (9, 1, 1), (3, 3, 1), (7, 1, 3)]:
    color, size, meta = rgb_at(dst / f"art_post-{no:02d}_r{r}c{c}.png", 540, 720)
    print("   ", no, color, hex_rgb(COLORS[r - 1][c - 1]), size)
    good = good and size == (1080, 1440) and near(color, hex_rgb(COLORS[r - 1][c - 1]))
    good = good and not (meta["gps"] or meta["camera"] or meta["datetime"])
check(good, "どのマスも 1080x1440 で、元の絵の同じ場所の色になっている")
check((art.get_width(), art.get_height()) == (900, 1200) and len(art.get_layers()) == 1,
      "開いている画像は変わっていない")

print("2回目：同じ指定をもう一度")
run_proc(PROC, image=art, output_folder=dst, grid="3x4", rows=3, fit="crop", format="png")
check((dst / "art_post-01_r3c3 (2).png").exists() and (dst / "gpm-grid-split-report (2).csv").exists(),
      "上書きせず「(2)」をつけた")

print("3回目：正方形・3行・余白をつける（3:4 の絵を 1:1 の全体に入れる）")
d3 = OUT / "grid-split" / "pad"
d3.mkdir()
run_proc(PROC, image=art, output_folder=d3, grid="1x1", rows=3, fit="pad", format="png")
left, size, _ = rgb_at(d3 / "art_post-06_r2c1.png", 100, 540)
inner, _, _ = rgb_at(d3 / "art_post-06_r2c1.png", 1000, 540)
print("    2行目・1列目の左端:", left, "右寄り:", inner, "大きさ:", size)
check(size == (1080, 1080) and near(left, (255, 255, 255)), "左の端は白い余白になった")
check(near(inner, hex_rgb(COLORS[1][0])), "余白の内側には、元の絵が入っている")

print("4回目：レシピ（すきま 12px）")
d4 = OUT / "grid-split" / "gap"
d4.mkdir()
st = run_proc(PROC, image=art, output_folder=d4, grid="recipe",
              recipe_file=RECIPES / "example-gap.json", rows=1, fit="crop", format="png")
check(st == OK and len(list(d4.glob("art_post-*.png"))) == 9, "レシピの行の数（3行）で 9 枚を書き出した")
c1, size, _ = rgb_at(d4 / "art_post-09_r1c1.png", 540, 720)
c2, _, _ = rgb_at(d4 / "art_post-01_r3c3.png", 540, 720)
check(size == (1080, 1440) and near(c1, hex_rgb(COLORS[0][0])) and near(c2, hex_rgb(COLORS[2][2])),
      "すきまを入れても、マスの大きさと色の場所が合っている")
art.delete()

print("5回目：横長の写真を正方形・2行・JPEG")
ph = load(src / "photo_gps.jpg")
d5 = OUT / "grid-split" / "photo"
d5.mkdir()
st = run_proc(PROC, image=ph, output_folder=d5, grid="1x1", rows=2, fit="crop", format="jpeg", quality=90)
files = sorted(p.name for p in d5.glob("*.jpg"))
check(st == OK and len(files) == 6, "2行なので 6 枚")
_, size, meta = rgb_at(d5 / "photo_gps_post-01_r2c3.jpg", 10, 10)
check(size == (1080, 1080) and not (meta["gps"] or meta["camera"] or meta["datetime"]),
      "1080x1080 で、撮影場所・カメラ・日時がない")
ph.delete()

print("6回目：向きの情報がある写真（右側に赤い帯が来るのが正しい向き）")
ro = load(src / "rotated.jpg")
d6 = OUT / "grid-split" / "rot"
d6.mkdir()
run_proc(PROC, image=ro, output_folder=d6, grid="3x4", rows=3, fit="crop", format="png")
right, _, _ = rgb_at(d6 / "rotated_post-07_r1c3.png", 1000, 100)
left, _, _ = rgb_at(d6 / "rotated_post-09_r1c1.png", 60, 100)
print("    右上のマス:", right, "左上のマス:", left)
check(near(right, (220, 30, 30), 30) and near(left, (230, 230, 230), 30), "向きを直してから分けた")
check((ro.get_width(), ro.get_height()) == (800, 600), "開いている画像は回していない")
ro.delete()

print("断る場面")
bad = OUT / "grid-split" / "bad"
bad.mkdir()
img = load(src / "photo_gps.jpg")
rdir = OUT / "grid-split" / "recipes"
rdir.mkdir()
for name, body in {
    "huge.json": '{"version":1,"tile":[4000,4000],"columns":6,"rows":10}',
    "rows.json": '{"version":1,"tile":[1080,1440],"rows":11}',
    "gap.json": '{"version":1,"tile":[1080,1440],"gap":201}',
    "nan.json": '{"version":1,"tile":[1080,NaN]}',
    "float.json": '{"version":1,"tile":[1080.5,1440]}',
    "code.json": '{"version":1,"tile":[1080,1440],"cmd":"__import__(\\"os\\")"}',
}.items():
    (rdir / name).write_text(body, encoding="utf-8")
    check(run_proc(PROC, image=img, output_folder=bad, grid="recipe", recipe_file=rdir / name,
                   format="png") != OK, f"おかしなレシピ（{name}）は断った")
check(run_proc(PROC, image=img, output_folder=bad, grid="recipe", format="png") != OK,
      "レシピを選ばずに「レシピで決める」は断った")
check(run_proc(PROC, image=img, grid="3x4", format="png") != OK, "保存先を選ばなければ断った")
check(list(bad.iterdir()) == [], "断ったときは、何も書き出していない")
img.delete()
print("GPM-TEST-OK")
