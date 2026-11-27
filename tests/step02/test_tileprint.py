# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-12 掲示物の分割印刷）
import hashlib, os, re, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, tileprint

PROC = "plug-in-gpm-tileprint"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "tile"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 7)], None


def srgb(layer, x, y):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))[:3]


def near(a, b, tol):
    return all(abs(int(p) - int(q)) <= tol for p, q in zip(a, b))


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


poster, _ = gimp_io.open_checked(FIXTURES / "step02" / "tile" / "poster.png")
before = (digest(poster), poster.get_width(), poster.get_height(), len(poster.get_layers()))
out = OUT / "tile_out"
out.mkdir()

print("1回目：最初の値のまま（A2・A4・のりしろ 10mm・余白 5mm・試し運転）")
st, (pv, pages, rows, cols, dpi, pdf), err = run(poster, output_folder=out)
plan = tileprint.make_plan(3000, 2121, "a2", "a4")
print("   ", tileprint.describe(plan))
for n in tileprint.notes(plan):
    print("   ", n)
check(st == OK and (pages, rows, cols) == (8, 2, 4), "A2 の横長は、A4 縦 8 枚（2 行 × 4 列）")
check(round(dpi) == 128 and tileprint.notes(plan), "3000px を 594mm に広げると 128dpi で、ぼやけると知らせる")
check(pdf == "" and list(out.iterdir()) == [], "試し運転なので、PDF は作らない")
check(pv.get_width() == 1200, "分け方の図を作った")
gimp_io.export_image(pv, PNG / "step02-tile-plan-a2.png", "png")

print("2回目：A3 にして PDF を書き出す")
st, (pv, pages, rows, cols, dpi, pdf), err = run(poster, poster="a3", dry_run=False, output_folder=out,
                                                 pdf_name="../../お知らせ")
plan = tileprint.make_plan(3000, 2121, "a3", "a4")
print("   ", tileprint.describe(plan))
print("    書き出し：", pdf)
check(st == OK and (pages, rows, cols) == (4, 2, 2), "A3 の横長は、A4 横 4 枚（2 行 × 2 列）")
check(round(dpi) == 181 and not tileprint.notes(plan), "181dpi なので、知らせる文はない")
check(pdf == "お知らせ.pdf" and [p.name for p in out.iterdir()] == ["お知らせ.pdf"], "「../../」は取り除き、保存先の中に作った")
data = (out / pdf).read_bytes()
check(data[:5] == b"%PDF-" and b"GPS" not in data and b"ExampleCam" not in data, "PDF の中に GPS やカメラ名の文字がない")
gimp_io.export_image(pv, PNG / "step02-tile-plan-a3.png", "png")

print("3回目：PDF を読みこんで、となりの紙と絵がつながっているかを見る")
img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(out / pdf)))
layers = img.get_layers()
names = [l.get_name() for l in layers]
mm = tuple(round(v) for v in gimp_io.page_mm(img))
print("    読みこんだページ：", names, f"1 ページの大きさ {mm[0]}x{mm[1]}mm")
check(len(layers) == 4 and mm == (297, 210), "PDF は A4 横 4 ページ")
page = {}
for l in layers:                                     # 名前の順に並べ直す（ページ 1 が 1-1）
    page[int(re.search(r"\d+", l.get_name()).group())] = l
f = img.get_width() / 297.0                          # 読みこんだときの 1mm の px
m, pw, ph, ov = 5, 287, 200, 10
# ページ 1（1-1）の右ののりしろの中と、ページ 2（1-2）の左の端から同じだけ入ったところは、ポスターの同じ点
# （ポスターの真ん中の縦の黒い線をよけて、のりしろの左の端から 2.5mm のところで比べる）
pairs = [("1-1 右 ↔ 1-2 左", page[1], (m + pw - ov + 2.5, m + 60), page[2], (m + 2.5, m + 60)),
         ("1-1 下 ↔ 2-1 上", page[1], (m + 150, m + ph - ov / 2), page[3], (m + 150, m + ov / 2)),
         ("1-2 下 ↔ 2-2 上", page[2], (m + 60, m + ph - ov / 2), page[4], (m + 60, m + ov / 2))]
for label, la, (ax, ay), lb, (bx, by) in pairs:
    a, b = srgb(la, round(ax * f), round(ay * f)), srgb(lb, round(bx * f), round(by * f))
    print(f"    {label}：{a} ／ {b}")
    check(sum(a) < sum(b) - 20, f"{label}：のりしろの側はうすい灰色が重なって、少し暗い")
# のりしろの灰色（35%）をはずして比べる：a = b × (1 - 0.35) + 158 × 0.35
    check(near([(x - 158 * 0.35) / 0.65 for x in a], b, 12), f"{label}：灰色をはずすと、同じ色（絵がつながっている）")
ex, ey = plan.spare
print(f"    余り：左右 {ex:.1f}mm・上下 {ey:.1f}mm ずつ")
corner = {"1-1 の左上": srgb(page[1], round((m + ex / 2) * f), round((m + ey / 2) * f)),
          "2-2 の右下": srgb(page[4], round((m + pw - ex / 2) * f), round((m + ph - ey / 2) * f)),
          "1-1 の絵の始まりの内側": srgb(page[1], round((m + ex + 3) * f), round((m + ey + 3) * f))}
for k, v in corner.items():
    print(f"    {k}：{v}")
check(corner["1-1 の左上"] == corner["2-2 の右下"] == (255, 255, 255), "左上の紙の左上と、右下の紙の右下は、どちらも余り（白）")
check(corner["1-1 の絵の始まりの内側"] != (255, 255, 255), "余りの内側から絵が始まる（ポスターは真ん中）")
white = srgb(page[1], round(2 * f), round(100 * f))
print(f"    紙の余白（左の端から 2mm）：{white}")
check(white == (255, 255, 255), "プリンターの余白には、何も印刷しない")
for n, l in page.items():                           # 記事の画像：見えるのを 1 ページずつにして書き出す
    for l2 in layers:
        l2.set_visible(l2 is l)
    gimp_io.export_image(img, PNG / f"step02-tile-page{n}.png", "png")
img.delete()

print("4回目：のりしろ 0mm にすると")
st, r, err = run(poster, poster="a3", overlap=0.0)
plan0 = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=0.0)
print("   ", tileprint.describe(plan0))
for n in tileprint.notes(plan0):
    print("   ", n)
check(st == OK and r[1] == 4 and tileprint.notes(plan0), "枚数は同じ 4 枚。のりしろが狭いと知らせる")

print("5回目：余りを px にしても、左＋ポスター＋右が紙を並べた全体とぴったり同じ（150dpi・のりしろ 1mm・余白 8mm）")
plan5 = tileprint.make_plan(3000, 2121, "a3", "a4", overlap=1.0, margin=8.0)
(l5, r5), (t5, b5) = tileprint.spare_px(plan5, 150)
grid = tileprint.tile_px(plan5, plan5.cols - 1, 150, plan5.sheet[0]) + round((plan5.sheet[0] - 16) * 150 / 25.4)
P = round(plan5.poster[0] * 150 / 25.4)
print(f"    余り {plan5.spare[0]:.1f}mm → 左 {l5}px・右 {r5}px（ポスター {P}px・紙を並べた全体 {grid}px）")
sep = round(plan5.spare[0] * 150 / 25.4)
print(f"    左右を別々に丸めると：{sep}px ずつ（左＋ポスター＋右 = {2 * sep + P}px。全体と {grid - 2 * sep - P}px ずれる）")
check(l5 + P + r5 == grid and r5 - l5 == 1, "割り切れない 1px は右に足し、合計がぴったり合う")
out5 = OUT / "tile_out5"
out5.mkdir()
st, r, err = run(poster, poster="a3", overlap=1.0, margin=8.0, dpi="150", dry_run=False, output_folder=out5,
                 pdf_name="px")
pl = Gimp.get_pdb().lookup_procedure("file-pdf-load")
cfg = pl.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("file", Gio.File.new_for_path(str(out5 / "px.pdf")))
cfg.set_property("width", round(297 * 150 / 25.4))       # A4 横を 150dpi の px で読みこむ
cfg.set_property("height", round(210 * 150 / 25.4))
cfg.set_property("keep-ratio", False)
cfg.set_property("antialias", False)                      # 境目をぼかさない
img5 = pl.run(cfg).index(1)
pg = {int(re.search(r"\d+", l.get_name()).group()): l for l in img5.get_layers()}
m5, W5 = round(8 * 150 / 25.4), img5.get_width()
y5 = img5.get_height() // 2


def row(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, y5, W5, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def first_ink(b, rng):
    return next(x for x in rng if min(b[3 * x:3 * x + 3]) < 250)


x_left = first_ink(row(pg[1]), range(W5))
x_right = first_ink(row(pg[2]), range(W5 - 1, -1, -1))
area_end = m5 + round((plan5.sheet[0] - 16) * 150 / 25.4)
print(f"    PDF（150dpi で読みこみ）：1-1 の絵の始まり {x_left - m5}px／1-2 の絵の終わりから右の端まで {area_end - 1 - x_right}px")
check(img5.get_width() == round(297 * 150 / 25.4), "PDF を書き出したときと同じ 150dpi で読みこんだ")
check((x_left - m5, area_end - 1 - x_right) == (l5, r5), "PDF の中でも、左の余りと右の余りが計算どおり")
img5.delete()

print("6回目：断るもの")
st, r, err = run(poster, dry_run=False)
check(st == ERR, f"フォルダを選ばずに書き出そうとすると断った（{err}）")
link = OUT / "tile_link"
link.symlink_to(out)
n_images = len(Gimp.get_images())
st, r, err = run(poster, poster="a3", dry_run=False, output_folder=link)
check(st == ERR and len(Gimp.get_images()) == n_images, f"リンクのフォルダには書き出さず、作りかけの画像を残していない（{err}）")
st, r, err = run(poster, poster="a3", sheet="a3")
check(st == ERR, f"仕上がりと紙が同じ大きさなら断った（{err}）")
check([p.name for p in out.iterdir()] == ["お知らせ.pdf"], "断ったときは、何も書いていない")
check((digest(poster), poster.get_width(), poster.get_height(), len(poster.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
