# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-21 塗りつぶしレイヤー）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl

PROC = "plug-in-gpm-fill-layer"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("fill-layer")
W, H = 100, 40


def seen(img, x, y):
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    b = m.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    d.delete()
    return list(b)[:4]


def raw(layer, x, y):
    b = layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    return list(b)[:3]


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


def names(img):
    return [l.get_name() for l in img.get_layers()]


def sample():
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    photo = Gimp.Layer.new(img, "写真", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(photo, None, 0)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new("#C08040"))
    photo.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return img, photo


def rgba(c):
    return [round(v, 4) for v in c.get_rgba()]


print("0回目：失敗の確認（プラグインを使わずに）")
img, photo = sample()
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#112233"))
Gimp.context_set_background(Gegl.Color.new("#FFCC00"))
path = Gimp.Path.new(img, "四角")
img.insert_path(path, None, 0)
path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, [0.0, 0.0] * 3 + [100.0, 0.0] * 3 + [100.0, 40.0] * 3 + [0.0, 40.0] * 3, True)
v = Gimp.VectorLayer.new(img, path)
img.insert_layer(v, None, 0)
Gimp.context_pop()
print("    描画色 #112233・背景色 #FFCC00 で作ったベクターレイヤーの中 [50, 20]:", seen(img, 50, 20)[:3])
check(seen(img, 50, 20)[:3] == [255, 204, 0], "新しいベクターレイヤーの塗りは、描画色ではなく背景色（#FFCC00）になった")
check(v.get_enable_stroke() and v.get_stroke_width() == 6.0, "線も、最初からついていた（太さ 6）")
try:
    Gimp.DrawableFilter.new(photo, "gegl:linear-gradient", "グラデ")
    hidden = False
except Exception:
    hidden = True
check(hidden, "GEGL のグラデーション（gegl:linear-gradient）は、非破壊フィルターとして作れなかった")

print("1回目：ベタ塗りを足す")
img, photo = sample()
Gimp.context_set_foreground(Gegl.Color.new("#112233"))
Gimp.context_set_background(Gegl.Color.new("#445566"))
fg0, bg0 = rgba(Gimp.context_get_foreground()), rgba(Gimp.context_get_background())
st, layer = run_get(img, [photo], action="add", kind="solid", color1="#3366CC")
print("    レイヤー:", names(img), "／種類:", type(layer).__name__ if layer else None)
print("    見える色 左上", seen(img, 0, 0)[:3], "右下", seen(img, W - 1, H - 1)[:3], "／写真の画素", raw(photo, 5, 5))
check(st == OK and isinstance(layer, Gimp.VectorLayer) and names(img) == ["ベタ塗り：#3366CC", "写真"],
      "写真のすぐ上に、ベクターレイヤーの「ベタ塗り：#3366CC」を足した")
check(seen(img, 0, 0)[:3] == [51, 102, 204] and seen(img, W - 1, H - 1)[:3] == [51, 102, 204]
      and raw(photo, 5, 5) == [192, 128, 64], "四隅まで塗られ、写真の画素はそのまま")
check(not layer.get_enable_stroke() and "gpm-fill-layer" in layer.get_parasite_list(), "線はなし、印がある")
check(rgba(Gimp.context_get_foreground()) == fg0 and rgba(Gimp.context_get_background()) == bg0,
      "描画色と背景色は、元のまま")

print("2回目：色を変える")
st, _ = run_get(img, [layer], action="recolor", color1="#CC3333")
print("    見える色", seen(img, 50, 20)[:3], "／名前", layer.get_name())
check(st == OK and seen(img, 50, 20)[:3] == [204, 51, 51] and layer.get_name() == "ベタ塗り：#CC3333",
      "あとから色を変えられた（名前も変わった）")

print("3回目：画像を広げる")
img.resize(160, 60, 0, 0)
photo.resize_to_image_size()
print("    広げたところ", seen(img, 150, 50))
check(seen(img, 150, 50)[:3] != [204, 51, 51], "画像を広げても、ベタ塗りは広がらない（パスは元の大きさのまま）")
st, _ = run_get(img, [layer], action="fit", color1="#CC3333")
print("    合わせたあと", seen(img, 150, 50)[:3])
check(st == OK and seen(img, 150, 50)[:3] == [204, 51, 51], "「画像に合わせる」で、広げたところまで塗られた")

print("4回目：XCF に保存して開き直す")
xcf = dst / "fill.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(xcf)), None)
img2 = load(xcf)
top = img2.get_layers()[0]
print("    種類:", type(top).__name__, "印:", list(top.get_parasite_list()))
check(isinstance(top, Gimp.VectorLayer) and "gpm-fill-layer" in top.get_parasite_list(),
      "XCF でも、ベクターレイヤーと印が残った")
st, _ = run_get(img2, [top], action="recolor", color1="#228B22")
check(st == OK and seen(img2, 10, 10)[:3] == [34, 139, 34], "開き直したあとも、色を変えられた")

print("5回目：グラデーションとパターン")
img, photo = sample()
st, g = run_get(img, [photo], action="add", kind="gradient", color1="#FF0000", color2="#0000FF")
l, m, r = seen(img, 0, 5)[:3], seen(img, 50, 5)[:3], seen(img, W - 1, 5)[:3]
print("    左", l, "真ん中", m, "右", r)
check(st == OK and l[0] > 250 and l[2] < 5 and r[2] > 250 and r[0] < 5 and 100 < m[0] < 160 and 100 < m[2] < 160,
      "左から右へ、赤→青のグラデーション（ふつうのレイヤー）")
st2, _ = run_get(img, [g], action="recolor", color1="#00FF00")
check(st2 != OK and seen(img, 0, 5)[:3] == l, "グラデーションの「色を変える」は断った（画素なので作り直す）")
img.remove_layer(g)
st, p = run_get(img, [photo], action="add", kind="pattern", color1="#3366CC", pattern="Blue Grid")
print("    パターン", seen(img, 0, 0)[:3], seen(img, 7, 7)[:3], "／名前", p.get_name() if p else None)
check(st == OK and seen(img, 0, 0)[:3] != [192, 128, 64] and p.get_name() == "パターン：Blue Grid",
      "GIMP に入っているパターン（Blue Grid）で塗った")

print("断る場面")
img, photo = sample()
before = names(img)
for bad, why in ((dict(kind="pattern", pattern="/tmp/evil.pat"), "ファイルの場所をパターンの名前にしても断った"),
                 (dict(kind="pattern", pattern="ない模様"), "GIMP に入っていないパターンは断った"),
                 (dict(kind="solid", color1="red"), "色が #RRGGBB でなければ断った")):
    args = dict(action="add", color1="#3366CC")
    args.update(bad)
    st, _ = run_get(img, [photo], **args)
    check(st != OK and names(img) == before, why)
st, _ = run_get(img, [photo], action="recolor", color1="#000000")
check(st != OK and raw(photo, 5, 5) == [192, 128, 64], "印のないレイヤーの「色を変える」は断り、画素も変えなかった")
st, layer = run_get(img, [], action="add", kind="solid", color1="#3366CC")
check(st == OK and names(img)[0] == "ベタ塗り：#3366CC", "レイヤーを選ばないときは、いちばん上に足した")
print("GPM-TEST-OK")
