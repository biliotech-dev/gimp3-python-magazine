# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-34 比率を変えた画像を作る）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, recompose
PROC = "plug-in-gpm-recompose"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    before = {i.get_id() for i in Gimp.get_images()}
    r = proc.run(cfg)
    made = [i for i in Gimp.get_images() if i.get_id() not in before]
    made.sort(key=lambda i: i.get_id())
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], made
    return r.index(0), list(r.index(1)), made


def fill_sel(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def photo():
    """480×270（16:9）。左に赤い丸（直径 100、中心 x=110）、右に細かい白黒の市松（x=300〜469、1 画素ごと）。"""
    img = Gimp.Image.new(480, 270, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "写真", 480, 270, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 480, 270)
    fill_sel(img, l, "#e8e8e8")
    img.select_ellipse(Gimp.ChannelOps.REPLACE, 60, 85, 100, 100)
    fill_sel(img, l, "#d02020")
    w, h = 170, 190
    data = bytearray()
    for y in range(h):
        for x in range(w):
            data += b"\x00\x00\x00" if (x + y) % 2 else b"\xff\xff\xff"
    buf = l.get_buffer()
    buf.set(Gegl.Rectangle.new(300, 40, w, h), "R'G'B' u8", bytes(data))
    buf.flush()
    l.update(300, 40, w, h)
    return img, l


def reds(im):
    """赤い丸の画素の数（平らにした複製で数える）。"""
    d = im.duplicate()
    d.flatten()
    w, h = d.get_width(), d.get_height()
    px = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
    d.delete()
    return sum(1 for i in range(0, len(px), 3) if px[i] > 180 and px[i + 1] < 80 and px[i + 2] < 80)


img, layer = photo()
ALL = reds(img)
print(f"1回目：480×270 の写真（左に赤い丸 {ALL} 画素、右に細かい市松）。比率 1:1・4:5・9:16、既定の「見るだけ」")
st, lines, made = run(img)
for t in lines:
    print("    " + t)
check(st == OK and "まだ作っていません" in lines[0] and not made, "見るだけのときは、新しい画像を開いていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "新しい画像を開くツールなので、メニューは「ファイル」")

print("2回目：切りぬいた画像を作る")
st, lines, made = run(img, preview=False)
print("    " + lines[0])
for im in made:
    print(f"    {im.get_width()}×{im.get_height()}：赤い丸 {reds(im)} 画素")
check(st == OK and [(i.get_width(), i.get_height()) for i in made] == [(270, 270), (216, 270), (151, 270)],
      "比率ごとに 3 枚（270×270・216×270・151×270）")
check(all(reds(i) == ALL for i in made) and (img.get_width(), img.get_height()) == (480, 270),
      "どの画像にも赤い丸がぜんぶ入った（元の画像は 480×270 のまま）")
for im in made:
    im.delete()

print("3回目：選択範囲を必ず入れる・広げる")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 320, 100, 100, 60)
st, lines, made = run(img, ratios="9:16")
print("    右の市松の中を選んで 9:16： " + lines[1])
print("    " + lines[2])
c1 = st == OK and "x=" in lines[1] and 269 <= int(lines[1].split("x=")[1].split(",")[0]) <= 320
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 300, 60)
st, lines, made = run(img, ratios="9:16")
print("    幅 300 の選択範囲で 9:16： " + lines[0])
c2 = st != OK
Gimp.Selection.none(img)
st, lines, made = run(img, ratios="9:16", mode="pad", preview=False)
print("    広げる 9:16： " + lines[1])
pim = made[0] if made else None
print(f"    できた画像：{pim.get_width()}×{pim.get_height()}・赤い丸 {reds(pim)} 画素・レイヤー {[l.get_name() for l in pim.get_layers()]}")
check(c1 and c2 and st == OK and (pim.get_width(), pim.get_height()) == (480, 854) and reds(pim) == ALL,
      "選択範囲は必ず入れ、入らないときは断った。広げるときは画像をそのまま真ん中に置いた")
pim.delete()

print("4回目：断る場面")
cases = []
for bad in ("1:0", "たて長", "1:1,2:1,3:1,4:1,5:1,6:1,7:1"):
    st, lines, made = run(img, ratios=bad)
    print(f"    「{bad}」： {lines[0]}")
    cases.append(st != OK and not made)
check(all(cases), "比率の形がちがうもの・7 個は断った")

print("5回目：大きい画像")
big = Gimp.Image.new(6000, 4000, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "白", 6000, 4000, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
bl.fill(Gimp.FillType.WHITE)
st, lines, made = run(big, ratios="1:1")
print("    6000×4000 の白い画像を 1:1： " + lines[1])
c1 = st == OK and "左上 x=1000, y=0" in lines[1]
st, lines, made = run(big, ratios="1:32", mode="pad")
print("    6000×4000 を 1:32 に広げる： " + lines[0])
c2 = st != OK and not made and "上限" in lines[0]
st, lines, made = run(big, ratios="32:1", mode="pad")
print("    6000×4000 を 32:1 に広げる： " + lines[0])
c3 = st != OK and not made
big.delete()
check(c1, "何もない画像の 1:1 は、元の大きさで真ん中（x=1000）")
check(c2 and c3, "広げたあとの大きさが上限を超える比率は、見るだけでも断った")

print("失敗 1：真ん中で切りぬいた（9:16）")
cw, ch = recompose.crop_size(480, 270, 9, 16)
c = img.duplicate()
c.crop(cw, ch, (480 - cw) // 2, 0)
print(f"    真ん中の {cw}×{ch}（左上 x={(480 - cw) // 2}）：赤い丸 {reds(c)} / {ALL} 画素")
check(reds(c) == 0, "左にいた赤い丸が、まるごと切れた")
c.delete()

print("失敗 2：比率に合わせて引きのばした（9:16）")
c = img.duplicate()
c.scale(cw, ch)
d = c.duplicate()
d.flatten()
px = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, cw, ch), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
xs = [i // 3 % cw for i in range(0, len(px), 3) if px[i] > 180 and px[i + 1] < 80 and px[i + 2] < 80]
ys = [i // 3 // cw for i in range(0, len(px), 3) if px[i] > 180 and px[i + 1] < 80 and px[i + 2] < 80]
print(f"    赤い丸の幅 {max(xs) - min(xs) + 1}・高さ {max(ys) - min(ys) + 1}（元は 100・100）")
check((max(xs) - min(xs) + 1) * 2 < max(ys) - min(ys) + 1, "丸が、たてに長いだ円になった")
c.delete()
d.delete()

print("失敗 3：明るさの坂を、縮めず・ぼかさずに見た（9:16）")
dd = img.duplicate()
dd.flatten()
g = bytes(dd.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 480, 270), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))
dd.delete()
e = recompose.energy([float(v) for v in g], 480, 270)
x, y = recompose.best_window(e, 480, 270, cw, ch)
c = img.duplicate()
c.crop(cw, ch, x, y)
print(f"    選んだ位置：左上 x={x}・赤い丸 {reds(c)} / {ALL} 画素（市松の 1 画素ごとの白黒を、目立つところとまちがえた）")
check(reds(c) == 0 and x >= 300, "細かい模様のほうを選び、赤い丸が入らなかった")
c.delete()

print("記事の画像：上は元の写真、下は 1:1・4:5・9:16 に切りぬいた画像")
st, lines, made = run(img, preview=False)
sheet = Gimp.Image.new(700, 580, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(sheet, "地", 700, 580, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
spots = [(img, 110, 10)] + list(zip(made, (10, 300, 536), (300, 300, 300)))
for src, x, y in spots:
    d = src.duplicate()
    d.flatten()
    l = Gimp.Layer.new_from_drawable(d.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, y)
    d.delete()
sheet.flatten()
shots = OUT / "recompose"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-recompose.png", "png")
sheet.delete()
for im in made:
    im.delete()
check((shots / "step03-recompose.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-recompose.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-recompose.png")
img.delete()
print("GPM-TEST-OK")
