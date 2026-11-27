# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-20 クリッピングマスク）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import adjust

PROC = "plug-in-gpm-clip-layer"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("clip-layer")
W, H = 100, 60


def new_layer(img, name, color, box=None, parent=None):
    layer = Gimp.Layer.new(img, name, W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, parent, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    paint(img, layer, box or (0, 0, W, H), color)
    return layer


def paint(img, layer, box, color):
    Gimp.context_push()
    img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def sample():
    """下から「背景」（全面 #C08040）、「形」（左半分だけ白）、「模様」（全面 青）。"""
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    bg = new_layer(img, "背景", "#C08040")
    shape = new_layer(img, "形", "#FFFFFF", (0, 0, 50, 60))
    tex = new_layer(img, "模様", "#0000FF")
    return img, bg, shape, tex


def seen(img, x, y):
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    b = m.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    d.delete()
    return list(b)[:3]


def run(image, layer, action="clip"):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    cfg.set_property("action", action)
    return proc.run(cfg).index(0)


def names(img):
    out = []

    def visit(items, depth):
        for l in items:
            out.append("  " * depth + l.get_name())
            if l.is_group():
                visit(l.get_children(), depth + 1)
    visit(img.get_layers(), 0)
    return out


BLUE, BG, WHITE = [0, 0, 255], [192, 128, 64], [255, 255, 255]

print("比べるため：グループに入れずに、模様を「背景に合わせて切り抜く」にする（プラグインは使わない）")
img, bg, shape, tex = sample()
tex.set_composite_mode(Gimp.LayerCompositeMode.CLIP_TO_BACKDROP)
print(f"    左（形のあるところ）{seen(img, 10, 10)}／右（形のないところ）{seen(img, 80, 10)}")
check(seen(img, 80, 10) == BLUE, "グループに入れないと、下のすべて（背景も）が「背景」になり、右も青のまま")
img.delete()

print("比べるため：形の透明度からマスクを作る（プラグインは使わない）")
img, bg, shape, tex = sample()
img.select_item(Gimp.ChannelOps.REPLACE, shape)
tex.add_mask(tex.create_mask(Gimp.AddMaskType.SELECTION))
Gimp.Selection.none(img)
before = seen(img, 80, 10)
paint(img, shape, (50, 0, 50, 60), "#FFFFFF")          # あとから形を右に描き足す
print(f"    右：描き足す前 {before}／描き足したあと {seen(img, 80, 10)}")
check(before == BG and seen(img, 80, 10) == WHITE, "マスクは作ったときの形のまま。描き足した形には、模様がついてこない")
img.delete()

print("0回目：模様を、すぐ下の「形」にクリップ")
img, bg, shape, tex = sample()
st = run(img, tex)
print("    レイヤー:", names(img))
print(f"    左 {seen(img, 10, 10)}／右 {seen(img, 80, 10)}")
group = img.get_layers()[0]
check(st == OK and names(img) == ["クリップ：形", "  模様", "  形", "背景"], "「クリップ：形」のグループに、模様と形を入れた")
check(seen(img, 10, 10) == BLUE and seen(img, 80, 10) == BG, "模様は、形のあるところ（左）だけに見える")
check(tex.get_composite_mode() == Gimp.LayerCompositeMode.CLIP_TO_BACKDROP
      and group.get_mode() == Gimp.LayerMode.NORMAL and adjust.CLIP_PARASITE in group.get_parasite_list(),
      "模様は「背景に合わせて切り抜く」、グループはふつう、グループに印がある")

print("1回目：あとから形を描き足す")
paint(img, shape, (50, 0, 50, 60), "#FFFFFF")
print(f"    右 {seen(img, 80, 10)}")
check(seen(img, 80, 10) == BLUE, "描き足した形にも、模様がついてきた（画素もマスクも作っていない）")

print("2回目：もう1枚（赤い帯）を、同じ形に重ねてクリップ")
band = new_layer(img, "帯", "#E00000", (0, 0, 100, 10))
st = run(img, band)
print("    レイヤー:", names(img))
check(st == OK and names(img) == ["クリップ：形", "  帯", "  模様", "  形", "背景"], "同じグループのいちばん上に入った")

print("3回目：XCF に保存して開き直す")
xcf = dst / "clip.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(xcf)), None)
back = load(xcf)
g2 = back.get_layers()[0]
kids = [(c.get_name(), c.get_composite_mode().value_nick) for c in g2.get_children()]
print("    中身:", kids, "印:", g2.get_parasite_list())
check(adjust.CLIP_PARASITE in g2.get_parasite_list() and kids[0][1] == "clip-to-backdrop",
      "XCF に保存しても、印とクリップの合成が残った")
back.delete()

print("4回目：帯のクリップを外す・形を選んで全部外す")
st = run(img, band, "release")
print("    レイヤー:", names(img))
check(st == OK and names(img) == ["帯", "クリップ：形", "  模様", "  形", "背景"]
      and band.get_composite_mode() == Gimp.LayerCompositeMode.AUTO, "帯はグループの外（すぐ上）に出て、合成は「自動」に戻った")
st = run(img, shape, "release")
print("    レイヤー:", names(img))
check(st == OK and names(img) == ["帯", "模様", "形", "背景"], "形を選ぶと全部外し、グループも消した")
check(seen(img, 80, 50) == BLUE, "外したあとは、模様が全体に見える（元に戻った）")
img.delete()

print("断る場面")
img, bg, shape, tex = sample()
before = names(img)
check(run(img, bg) != OK, "いちばん下のレイヤーは、下がないので断った")
check(run(img, tex, "release") != OK, "クリップのグループの外では、外すものがないので断った")
plain = Gimp.GroupLayer.new(img, "クリップ：にせもの")
img.insert_layer(plain, None, 0)
inner = new_layer(img, "中", "#00FF00", parent=plain)
check(run(img, inner, "release") != OK, "名前が「クリップ：」でも、印のないグループは触らない")
img.remove_layer(plain)
proc = Gimp.get_pdb().lookup_procedure(PROC)
cfg = proc.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("image", img)
cfg.set_core_object_array("drawables", [tex, shape])
check(proc.run(cfg).index(0) != OK and names(img) == before, "2枚を選んだときは断った")
shape.set_lock_position(True)
check(run(img, tex) != OK and names(img) == before, "位置の鍵がかかった形は動かさず、何も変えなかった")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
