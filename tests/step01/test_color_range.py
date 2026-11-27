# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-23 色域指定）
import os, sys, colorsys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl

PROC = "plug-in-gpm-color-range"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("color-range")
COLORS = ["#FF0000", "#FF002A", "#E0AC69", "#C68642", "#8D5524", "#0000FF", "#808080", "#FFFFFF", "#000000"]
W, H = 10 * len(COLORS), 20


def run_get(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    if drawables:
        cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def picked(img):
    """どの色の帯が選ばれたか（上半分の真ん中の行で見る）。"""
    return [c for i, c in enumerate(COLORS) if Gimp.Selection.value(img, i * 10 + 5, 5) > 127]


def sample():
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "見本", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    for i, c in enumerate(COLORS):                       # 上半分に色の帯。下半分は透明のまま
        img.select_rectangle(Gimp.ChannelOps.REPLACE, i * 10, 0, 10, 10)
        Gimp.context_push()
        Gimp.context_set_foreground(Gegl.Color.new(c))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
        Gimp.context_pop()
    Gimp.Selection.none(img)
    return img, layer


def rawpx(layer, x, y):
    b = layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    return list(b)


img, layer = sample()
before = [rawpx(layer, i * 10 + 5, 5) for i in range(len(COLORS))]

print("0回目：失敗の確認（プラグインを使わずに）")
print("    色で選ぶときの、しきい値:", Gimp.context_get_sample_threshold_int())
img.select_color(Gimp.ChannelOps.REPLACE, layer, Gegl.Color.new("#E0AC69"))
print("    #E0AC69 で「色で選ぶ」:", picked(img))
check(picked(img) == ["#E0AC69"], "1つの色で選ぶと、近い色だけ。見本の #C68642 は入らなかった")
hsv_blue = colorsys.rgb_to_hsv(0, 0, 1)
yb = list(layer.get_buffer().get(Gegl.Rectangle.new(55, 5, 1, 1), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))[0]
print("    真っ青 #0000FF：HSV の V =", hsv_blue[2], "／Y' =", yb)
check(hsv_blue[2] == 1.0 and yb < 100, "真っ青は、HSV の V では最大（1.0）。見た目の明るさ Y' は 70 と暗い")
Gimp.Selection.none(img)

print("1回目：ハイライト")
st, n = run_get(img, [layer], preset="highlights", operation="replace")
print("    選んだ帯:", picked(img), "／画素の数", n)
check(st == OK and picked(img) == ["#FFFFFF"], "ハイライトは白だけ。真っ青は入らない（Y' で決める）")
check(Gimp.Selection.value(img, 75, 15) == 0, "透明なところ（下半分）は選ばない")

print("2回目：赤系（0度をまたぐ）")
st, n = run_get(img, [layer], preset="reds", operation="replace")
print("    選んだ帯:", picked(img))
check(st == OK and "#FF0000" in picked(img) and "#FF002A" in picked(img), "赤系は、色相 0 度の赤と、約 350 度の赤の両方を選んだ")
check("#8D5524" in picked(img) and "#E0AC69" not in picked(img), "色相 28 度の #8D5524 も赤系に入った。色相 34 度の #E0AC69 は入らない")
st, _ = run_get(img, [layer], preset="blues", operation="add")
print("    青系を足す:", picked(img))
check(st == OK and picked(img) == ["#FF0000", "#FF002A", "#8D5524", "#0000FF"], "「足す」で、青系を今の選択範囲に足した")
st, _ = run_get(img, [layer], preset="blues", operation="subtract")
check(st == OK and picked(img) == ["#FF0000", "#FF002A", "#8D5524"], "「引く」で、青系を外した")

print("3回目：見本の色（描画色から。スポイトで拾った色）")
def pick_fg(color, **widths):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    try:
        return run_get(img, [layer], preset="sample-fg", operation="replace", **widths)
    finally:
        Gimp.context_pop()
st, n = pick_fg("#E0AC69")
print("    見本 #E0AC69 で選んだ帯:", picked(img))
check(st == OK and picked(img) == ["#E0AC69", "#C68642"], "見本 #E0AC69 からは、#E0AC69 と近い #C68642 を選んだ")
st, n = pick_fg("#8D5524")
print("    見本 #8D5524 で選んだ帯:", picked(img))
check(st == OK and picked(img) == ["#C68642", "#8D5524"], "見本 #8D5524 からは、#8D5524 と近い #C68642 を選んだ")
st, n = pick_fg("#E0AC69", val_width=0.05)
print("    明度の幅 0.05 で選んだ帯:", picked(img))
check(st == OK and picked(img) == ["#E0AC69"], "明度の幅を 0.05 に狭めると、少し暗い #C68642 は入らなかった")
print("4回目：見本の色（選択範囲の平均から）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 42, 2, 6, 6)          # #8D5524 の帯の中を小さく囲む
st, n = run_get(img, [layer], preset="sample-sel", operation="replace")
print("    #8D5524 の帯を囲んで選んだ帯:", picked(img))
check(st == OK and picked(img) == ["#C68642", "#8D5524"], "囲んだところの平均（#8D5524）を見本にして、近い #C68642 も選んだ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 20, 0, 20, 10)       # #E0AC69 と #C68642 の帯をまたいで囲む
st, n = run_get(img, [layer], preset="sample-sel", operation="replace")
print("    2つの帯をまたいで選んだ帯:", picked(img))
check(st == OK and picked(img) == ["#E0AC69", "#C68642"], "2つの帯をまたいで囲むと、その平均に近い2つを選んだ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 12, 20, 5)         # 透明なところだけ
sel_before = Gimp.Selection.value(img, 5, 14)
st, _ = run_get(img, [layer], preset="sample-sel", operation="replace")
check(st != OK and Gimp.Selection.value(img, 5, 14) == sel_before, "透明なところだけを囲んだときは断り、選択範囲も変えなかった")
Gimp.Selection.none(img)
st, _ = run_get(img, [layer], preset="sample-sel", operation="replace")
check(st != OK, "何も囲んでいないときは断った")

print("5回目：画像より小さく、ずれたレイヤー")
img2 = Gimp.Image.new(60, 30, Gimp.ImageBaseType.RGB)
small = Gimp.Layer.new(img2, "小さい白", 10, 5, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img2.insert_layer(small, None, 0)
small.fill(Gimp.FillType.WHITE)
small.set_offsets(50, 5)
st, n = run_get(img2, [small], preset="highlights", operation="replace")
_, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(img2)
print("    選択範囲の外枠:", (x1, y1, x2, y2), "／画素の数", n)
check(st == OK and (x1, y1, x2, y2) == (50, 5, 60, 10) and n == 50, "レイヤーの位置どおりに選んだ（画像の座標に直した）")

print("断る場面と、変えないもの")
check([rawpx(layer, i * 10 + 5, 5) for i in range(len(COLORS))] == before, "画素は変わっていない")
check(len(img.get_channels()) == 0, "作業用のチャンネルは残っていない")
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
sel_before = picked(img)
st, _ = run_get(img, [group], preset="sample-fg", operation="replace")
check(st != OK and picked(img) == sel_before, "グループを選んだときは断り、選択範囲も変えなかった")
st, _ = run_get(img, [layer, group], preset="sample-fg", operation="replace")
check(st != OK, "2枚を選んだときは断った")
print("GPM-TEST-OK")
