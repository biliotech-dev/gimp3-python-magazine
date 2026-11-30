# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-33 面に貼る）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, decal
PROC = "plug-in-gpm-decal"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, layers=(), **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(layers))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def fill_rect(img, layer, color, x, y, w, h):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def shade(hex6, f):
    r, g, b = (int(hex6[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(min(255, int(c * f)) for c in (r, g, b))


def shirt(color):
    """320×220 の布の写真（色 color）。y=110 に、なだらかなしわの影（いちばん暗いところは半分）。上に 160×60 の「ロゴ」。"""
    img = Gimp.Image.new(320, 220, Gimp.ImageBaseType.RGB)
    base = Gimp.Layer.new(img, "シャツ", 320, 220, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, 0)
    fill_rect(img, base, color, 0, 0, 320, 220)
    for d in range(-12, 13):
        fill_rect(img, base, shade(color, 1 - 0.5 * (1 - abs(d) / 12)), 0, 110 + d, 320, 1)
    logo = Gimp.Layer.new(img, "ロゴ", 160, 60, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(logo, None, 0)
    logo.set_offsets(80, 80)
    fill_rect(img, logo, "#ffffff", 80, 80, 160, 60)
    fill_rect(img, logo, "#101010", 110, 104, 100, 12)
    return img, base, logo


def px(drawable, x, y):
    return "#" + bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8",
                                                 Gegl.AbyssPolicy.NONE)).hex()


def composite(img):
    """見えている状態を平らにした複製（元の画像は変えない）。"""
    dup = img.duplicate()
    dup.flatten()
    return dup


print("1回目：赤いシャツ（#c03030、y=110 にしわの影）の上に、白い「ロゴ」（160×60）。既定の「見るだけ」")
img, base, logo = shirt("#c03030")
st, lines = run(img, [logo])
for t in lines:
    print("    " + t)
check(st == OK and "まだ貼っていません" in lines[0] and len(img.get_layers()) == 2, "見るだけのときは、レイヤーを足していない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：貼る（陰影 70%・しわのゆがみ 4 画素・なめらかさ 3）")
st, lines = run(img, [logo], preview=False)
print("    " + lines[0])
names = [(l.get_name(), l.get_visible()) for l in img.get_layers()]
print(f"    レイヤー（上から、見えるか）：{names}")
new = img.get_layers()[0]
flat_px, fold_px = px(new, 10, 5), px(new, 10, 30)
print(f"    貼った絵の白いところ：しわのない y=85 は {flat_px}、しわの影の y=110 は {fold_px}")
print(f"    元の「ロゴ」の同じところ：{px(logo, 10, 5)}・{px(logo, 10, 30)}（変えていない）")
check(st == OK and names == [("ロゴ（面に貼った）", True), ("ロゴ", False), ("シャツ", True)], "新しいレイヤーを足し、元の絵は隠しただけ")
check(int(fold_px[1:3], 16) < int(flat_px[1:3], 16) - 60 and px(logo, 10, 30) == "#ffffff", "しわの影のところだけ、白が暗くなった（元の絵は白のまま）")
img2, b2, l2 = shirt("#c03030")
run(img2, [l2], preview=False, strength=0, wrinkle=0)
a = bytes(img2.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 60), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
img2.delete()
img3, b3, l3 = shirt("#c03030")
run(img3, [l3], preview=False, strength=0, wrinkle=6)
b = bytes(img3.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 60), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
img3.delete()
moved = sum(1 for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4])
print(f"    陰影 0%・ゆがみ 0 と、陰影 0%・ゆがみ 6 で、ちがう画素：{moved} 個（黒い帯のふちが、しわに沿ってずれた）")
check(0 < moved < 160 * 60 // 4, "しわのゆがみは、しわのまわりの少しの画素だけを動かす")

print("3回目：紺のシャツ（#202850）でも、白は白のまま")
navy, nb, nl = shirt("#202850")
st, lines = run(navy, [nl], preview=False)
nn = navy.get_layers()[0]
print(f"    {lines[2] if len(lines) > 2 else lines[-1]}")
print(f"    貼った絵の白いところ：しわのない y=85 は {px(nn, 10, 5)}、しわの影の y=110 は {px(nn, 10, 30)}")
check(st == OK and px(nn, 10, 5) == "#ffffff", "暗い布でも、しわのないところの白は #ffffff")

print("4回目：断る場面")
cases = []
st, lines = run(img, [base])
print(f"    いちばん下の「シャツ」を選んだ： {lines[0]}")
cases.append(st != OK)
st, lines = run(img, [logo, new])
print(f"    2 つ選んだ： {lines[0]}")
cases.append(st != OK)
grp = Gimp.GroupLayer.new(img, "まとめ")
img.insert_layer(grp, None, 0)
st, lines = run(img, [grp])
print(f"    グループを選んだ： {lines[0]}")
cases.append(st != OK)
img.remove_layer(grp)
big = Gimp.Image.new(2200, 1100, Gimp.ImageBaseType.RGB)
bb = Gimp.Layer.new(big, "写真", 2200, 1100, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(bb, None, 0)
huge = Gimp.Layer.new(big, "大きい絵", 2100, 1000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(huge, None, 0)
st, lines = run(big, [huge])
print(f"    2100×1000 の絵： {lines[0]}")
cases.append(st != OK)
big.delete()
check(all(cases) and len(img.get_layers()) == 3, "4 つとも断った（レイヤーも増えていない）")

print("5回目：しわの深さと、ゆがみの大きさ（陰影 0%・ゆがみ 4 画素で、ゆがみ 0 とくらべて動いた画素）")


def moved_pixels(img_, logo_):
    run(img_, [logo_], preview=False, strength=0, wrinkle=0)
    a_ = bytes(img_.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 60), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    img_.remove_layer(img_.get_layers()[0])
    logo_.set_visible(True)
    run(img_, [logo_], preview=False, strength=0, wrinkle=4)
    b_ = bytes(img_.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 60), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    img_.delete()
    return sum(1 for i in range(0, len(a_), 4) if a_[i:i + 4] != b_[i:i + 4])


import random
rnd = random.Random(3)
rough, rb, rl = shirt("#c03030")
fill_rect(rough, rb, "#c03030", 0, 0, 320, 220)           # しわを消して、明るさ ±2 のざらつきだけにする
noise = bytearray()
for _ in range(320 * 220):
    n = rnd.randint(-2, 2)
    noise += bytes((192 + n, 48 + n, 48 + n))
rb.get_buffer().set(Gegl.Rectangle.new(0, 0, 320, 220), "R'G'B' u8", bytes(noise))
rb.get_buffer().flush()
rb.update(0, 0, 320, 220)
m_rough = moved_pixels(rough, rl)
r2, _, l2r = shirt("#c03030")
m_red = moved_pixels(r2, l2r)
n2, _, l2n = shirt("#202850")
m_navy = moved_pixels(n2, l2n)
print(f"    しわのない赤い布（明るさ ±2 のざらつきだけ）：{m_rough} 個")
print(f"    紺のシャツ（しわの深さは明るさ 42→21）：{m_navy} 個")
print(f"    赤いシャツ（しわの深さは明るさ 91→45）：{m_red} 個")
check(m_rough == 0 and 0 < m_navy < m_red, "ざらつきだけの布は動かさず、浅いしわは、深いしわより少しだけ動かした")

print("失敗 1：絵をそのまま重ねた")
new.set_visible(False)
logo.set_visible(True)
c = composite(img)
cl = c.get_layers()[0]
print(f"    見えている白いところ：しわのない y=85 は {px(cl, 90, 85)}、しわの影の y=110 は {px(cl, 90, 110)}（シャツは {px(base, 10, 85)}・{px(base, 10, 110)}）")
check(px(cl, 90, 85) == px(cl, 90, 110) == "#ffffff", "しわの影の上でも同じ白。絵が布から浮いて見える")
c.delete()

print("失敗 2：絵を「乗算」で重ねた")
logo.set_mode(Gimp.LayerMode.MULTIPLY)
c = composite(img)
cl = c.get_layers()[0]
print(f"    白いはずのところ：{px(cl, 90, 85)}・黒い帯：{px(cl, 120, 106)}")
check(px(cl, 90, 85) == px(base, 10, 85), "白いところがシャツの赤になった（白は「何も変えない」色だから）")
c.delete()
logo.set_mode(Gimp.LayerMode.NORMAL)

print("失敗 3：写真の明るさを、そのまま絵に掛けた（紺のシャツ）")
nn.set_visible(False)
nl.set_visible(True)
dup = navy.duplicate()
for k, l in enumerate(dup.get_layers()):
    l.set_visible(k > 1)
dup.flatten()
rgb = bytes(dup.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(80, 80, 160, 60), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
dup.delete()
gray = decal.luma(rgb)
art = bytes(nl.get_buffer().get(Gegl.Rectangle.new(0, 0, 160, 60), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
naive = decal.apply(art, 160, 60, [v / 255 for v in gray], [0.0] * 9600, [0.0] * 9600)
print(f"    しわのないところの白：#{naive[(5 * 160 + 10) * 4:(5 * 160 + 10) * 4 + 3].hex()}（明るさ {gray[5 * 160 + 10]} / 255 を掛けた）")
print(f"    このツール（中央値 {sorted(gray)[len(gray) // 2]} で割る）：{px(nn, 10, 5)}")
check(naive[(5 * 160 + 10) * 4] < 60, "白い絵ぜんたいが、暗い灰色になった")

print("記事の画像：左はそのまま重ねた絵、右はこのツールで貼った絵（赤いシャツ）")
logo.set_visible(True)
new.set_visible(False)
left = composite(img)
logo.set_visible(False)
new.set_visible(True)
right = composite(img)
sheet = Gimp.Image.new(660, 240, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(sheet, "地", 660, 240, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
for src, x in ((left, 10), (right, 330)):
    l = Gimp.Layer.new_from_drawable(src.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, 10)
    src.delete()
sheet.flatten()
shots = OUT / "decal"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-decal.png", "png")
sheet.delete()
check((shots / "step03-decal.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-decal.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-decal.png")
img.delete()
navy.delete()
print("GPM-TEST-OK")
