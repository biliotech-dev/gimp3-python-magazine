# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-49 商品のメイン画像の目安）。AI ではない手元の操作だけ
import os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, mainimage as M
PROC = "plug-in-gpm-mainimage"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("mainimage")


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def show(lines):
    for line in lines:
        print("   ", line)


def paint(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def product(img, layer, cx, cy, d):
    """丸い商品（マグカップを上から見た形）：濃い青の丸に、明るい丸の中身。"""
    img.select_ellipse(Gimp.ChannelOps.REPLACE, cx - d / 2, cy - d / 2, d, d)
    paint(img, layer, "#2f5d7c")
    img.select_ellipse(Gimp.ChannelOps.REPLACE, cx - d * 0.38, cy - d * 0.38, d * 0.76, d * 0.76)
    paint(img, layer, "#c9a46b")


def make(w, h, bg, d, name=None, layer_bg=True):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    base = Gimp.Layer.new(img, "背景", w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, 0)
    if layer_bg:
        img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, w, h)
        paint(img, base, bg)
    item = Gimp.Layer.new(img, "商品", w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(item, None, 0)
    product(img, item, w / 2, h / 2, d)
    if name is None:
        return img
    path = src / name
    flat = img.duplicate()
    if name.endswith(".jpg"):
        gimp_io.flatten_onto(flat, "#ffffff")
    else:
        flat.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    gimp_io.export_image(flat, path, name.rsplit(".", 1)[1].replace("jpg", "jpeg"), quality=92)
    flat.delete()
    img.delete()
    return load(path)


def rgba(layer, w, h):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


print("失敗 1：「白っぽい画素の割合」で背景を見た")
img = make(1200, 1200, "#fafafa", 1056, "offwhite.png")
px = rgba(img.get_layers()[0], 1200, 1200)
top = px[:1200 * 4]
print(f"    上の端の画素で、どの色も 240 以上：{M.naive_white_ratio(top) * 100:.0f}%（白と判定）・純白（255,255,255）：{top.count(M.WHITE)} 個")
st, lines = run(img)
show(lines[1:3])
check(M.naive_white_ratio(top) == 1.0 and top.count(M.WHITE) == 0 and "× 背景" in lines[1] and "250,250,250" in lines[1],
      "白っぽく見える地は、純白ではなかった（250,250,250）。端の画素で純白かどうかを見る")
img.delete()

print("失敗 2：商品の大きさを「白でない画素の数 ÷ 全部」で測った")
img = make(1200, 1200, "#ffffff", 1056, "round.png")
px = rgba(img.get_layers()[0], 1200, 1200)
st, lines = run(img)
print(f"    白でない画素：{M.naive_fill(px) * 100:.0f}%")
show(lines[2:3])
check(M.naive_fill(px) < 0.85 and "○ 商品の大きさ" in lines[2] and "大きい方 88%" in lines[2],
      "丸い商品は、画素の数だと 61% で「小さい」になった。囲む四角だと 88%")

print("失敗 3：選んでいるレイヤーだけを読んだ")
img = make(1200, 1200, "#ffffff", 1056)
item = img.get_layers()[0]
px = rgba(item, 1200, 1200)
naive = M.edge_stats(px[:1200 * 4])
print(f"    「商品」のレイヤーの上の端：透明 {naive.clear} 個・純白 {naive.white} 個")
st, lines = run(img)
show(lines[1:2])
check(naive.clear == 1200 and lines[1].startswith("○ 背景"),
      "商品のレイヤーのまわりは透明だった。見えている状態（背景のレイヤーも重ねた絵）で測る")
img.delete()

print("1回目：白い背景・丸い商品（1200×1200 の PNG）。既定の「見るだけ」")
img = make(1200, 1200, "#ffffff", 1056, "good.png")
n0 = len(img.get_layers())
st, lines = run(img)
show(lines)
check(st == OK and lines[-1].startswith("目安：測った項目に × はありません") and len(img.get_layers()) == n0,
      "3 つとも ○。見るだけなので、レイヤーは増えていない")
img.delete()

print("2回目：商品が小さい JPEG（800×800、商品の直径 480px）。「印のレイヤーを足す」")
img = make(800, 800, "#ffffff", 480, "small.jpg")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 30, 30)
n0 = len(img.get_layers())
st, lines = run(img, mode="mark")
show(lines)
ok, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
group = img.get_layers()[0]
check(st == OK and "× が 1 個" in lines[-1] and "△ 長辺 800px" in lines[1] and "大きい方 60%" in lines[3],
      "長辺は △、商品の大きさは ×（60%）")
check(len(img.get_layers()) == n0 + 1 and group.get_name() == "メイン画像の目安" and len(group.get_children()) == 2
      and (x1, y1, x2, y2) == (10, 10, 40, 40),
      "足したのはグループ 1 つ（赤と青の四角）。選択範囲は元のまま")
flat = img.duplicate()
flat.flatten()
shots = OUT / "mainimage_photo"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(flat, shots / "step03-mainimage.png", "png")
flat.delete()
check((shots / "step03-mainimage.png").exists(), "記事の画像を書き出した（赤：囲む四角、青：85% の見本）")
img.delete()

print("3回目：まわりに灰色の枠（4px）をつけた")
img = make(1200, 1200, "#ffffff", 1056)
frame = Gimp.Layer.new(img, "枠", 1200, 1200, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
img.insert_layer(frame, None, 0)
img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 1200, 1200)
img.select_rectangle(Gimp.ChannelOps.SUBTRACT, 4, 4, 1192, 1192)
paint(img, frame, "#888888")
st, lines = run(img)
show(lines[1:3])
check("× 背景：端の画素の 100% が白ではない色" in lines[1] and "測りませんでした" in lines[2], "枠は、端の画素でわかった")
img.delete()

print("4回目：背景のない PNG（まわりが透明）")
img = make(1200, 1200, "#ffffff", 1056, "clear.png", layer_bg=False)
st, lines = run(img)
show(lines[1:3])
check("× 背景：端の画素の 100% が透明" in lines[1], "透明なまわりは、純白とは数えない")
img.delete()

print("5回目：大きい画像（4000×3000、商品の直径 2700px）")
img = make(4000, 3000, "#ffffff", 2700)
t = time.time()
st, lines = run(img)
sec = time.time() - t
show(lines)
check(st == OK and "1/2 に縮めて" in lines[-2] and "大きい方 90%" in lines[2], "縮めて測っても 90%（縮める前の 2700÷3000）")
check(sec < 60, "60 秒より短い時間で終わった")
img.delete()

print("6回目：断る場面")
img = make(600, 600, "#ffffff", 500)
st, lines = run(img, min_long=1200, zoom_long=1000)
print("    長辺の値の順がちがう： " + lines[0])
check(st != OK and "順がちがいます" in lines[0] and len(img.get_layers()) == 2, "断って、何も足さなかった")
img.delete()

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-mainimage.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-mainimage.png")
print("GPM-TEST-OK")
