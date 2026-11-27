# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-19 調整レイヤー）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl

PROC = "plug-in-gpm-adjust-layer"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("adjust-layer")
W, H = 100, 60


def new_layer(img, name, color, w=W, h=H, parent=None):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, parent, 0)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return layer


def sample():
    """下に「写真」（全面 #C08040）、その上に「文字」（左上 30x20、#C08040）。"""
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    photo = new_layer(img, "写真", "#C08040")
    text = new_layer(img, "文字", "#C08040", 30, 20)
    return img, photo, text


def seen(img, x, y):
    """見えている色（重ねた結果）。"""
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    b = m.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    d.delete()
    return list(b)[:3]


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
    out = []

    def visit(items, depth):
        for l in items:
            out.append("  " * depth + l.get_name())
            if l.is_group():
                visit(l.get_children(), depth + 1)
    visit(img.get_layers(), 0)
    return out


print("比べるため：ふつうのグループと、パススルーのグループに、色の反転をつける（プラグインは使わない）")
for mode in ("NORMAL", "PASS_THROUGH"):
    img, photo, text = sample()
    g = Gimp.GroupLayer.new(img, "g")
    img.insert_layer(g, None, 0)
    g.set_mode(getattr(Gimp.LayerMode, mode))
    f = Gimp.DrawableFilter.new(g, "gegl:invert-gamma", "反転")
    g.append_filter(f)
    print(f"    {mode}：見える色 {seen(img, 50, 50)}")
    if mode == "NORMAL":
        check(seen(img, 50, 50) == [192, 128, 64], "ふつうのグループでは、下のレイヤーに効かない（空のグループの中だけに効く）")
    else:
        check(seen(img, 50, 50) == [63, 127, 191], "パススルーのグループでは、下のレイヤーに効いた")
    img.delete()

print("0回目：明るさ +20（最初の値）を、写真のすぐ上に")
img, photo, text = sample()
st, g = run_get(img, [photo])
print("    レイヤー:", names(img))
print(f"    写真のところ：見える色 {seen(img, 50, 50)}／写真の画素 {raw(photo, 50, 50)}")
check(st == OK and names(img) == ["文字", "調整：明るさ +20", "写真"], "写真のすぐ上に「調整：明るさ +20」")
check(g.get_mode() == Gimp.LayerMode.PASS_THROUGH and len(g.get_children()) == 0, "パススルーの、空のグループ")
check(seen(img, 50, 50) != [192, 128, 64] and raw(photo, 50, 50) == [192, 128, 64],
      "見え方は変わったが、写真の画素はそのまま（非破壊）")
check(seen(img, 5, 5) == [192, 128, 64], "上にある「文字」には効かない")

g.set_opacity(50.0)
half = seen(img, 50, 50)
g.set_opacity(100.0)
g.set_visible(False)
off = seen(img, 50, 50)
g.set_visible(True)
print(f"    不透明度 50%：{half}／見えなくする：{off}")
check(192 < half[0] < 207 and off == [192, 128, 64], "不透明度 50% で効きが弱まり、見えなくすると元の見え方に戻った")
png = dst / "adjust.png"
from gpm_core import gimp_io
flat = img.duplicate()
gimp_io.flatten_onto(flat, "#FFFFFF")
gimp_io.export_image(flat, png, "png")
flat.delete()
pimg = load(png)
pc = list(pimg.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(50, 50, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
pimg.delete()
print(f"    PNG に書き出して開き直した色：{pc}")
check(pc == seen(img, 50, 50), "PNG には、調整をかけた見え方で書き出された")

print("1回目：XCF に保存して開き直す")
xcf = dst / "adjust.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(xcf)), None)
back = load(xcf)
bg_ = [l for l in back.get_layers() if l.get_name() == "調整：明るさ +20"][0]
fl = [(x.get_name(), x.get_operation_name()) for x in bg_.get_filters()]
print("    フィルター:", fl)
check(fl == [("調整：明るさ +20", "gegl:brightness-contrast")] and bg_.get_mode() == Gimp.LayerMode.PASS_THROUGH
      and seen(back, 50, 50) == seen(img, 50, 50), "XCF に保存しても、調整とパススルーが残った（あとから直せる）")
back.delete()
img.delete()

print("2回目：選んだレイヤーだけ（文字）に、色の反転")
img, photo, text = sample()
st, g = run_get(img, [text], kind="invert", scope="target")
print("    レイヤー:", names(img))
print(f"    文字のところ {seen(img, 5, 5)}／写真だけのところ {seen(img, 50, 50)}")
check(st == OK and names(img) == ["調整の範囲：文字", "  調整：色の反転", "  文字", "写真"], "ふつうのグループで、調整と文字を包んだ")
check(seen(img, 5, 5) == [63, 127, 191] and seen(img, 50, 50) == [192, 128, 64], "文字だけに効き、下の写真には効かない")
img.delete()

print("3回目：温かみ（+50 と -50）")
for s in (50, -50):
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    gray = new_layer(img, "灰色", "#808080")
    st, g = run_get(img, [gray], kind="warmth", strength=s)
    c = seen(img, 50, 50)
    print(f"    温かみ {s:+d}：灰色 [128, 128, 128] → {c}")
    if s > 0:
        check(st == OK and c[0] > 128 > c[2], "+ で、赤が増えて青が減った（目標の色温度 7500K）")
    else:
        check(st == OK and c[0] < 128 < c[2], "- で、青が増えて赤が減った（目標の色温度 5500K）")
    img.delete()

print("4回目：彩度 -100（白黒）・露出 +50")
img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
p = new_layer(img, "写真", "#C08040")
run_get(img, [p], kind="saturation", strength=-100)
c = seen(img, 50, 50)
print(f"    彩度 -100：{c}")
check(c[0] == c[1] == c[2], "彩度 -100 で、色がなくなった")
img.delete()
img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
p = new_layer(img, "灰色", "#808080")
run_get(img, [p], kind="exposure", strength=50)
c = seen(img, 50, 50)
print(f"    露出 +50（+1 EV）：灰色 128 → {c[0]}")
check(c[0] > 128, "露出 + で明るくなった")
img.delete()

print("断る場面")
img, photo, text = sample()
before = names(img)
text.set_lock_position(True)
check(run_get(img, [text], kind="invert", scope="target")[0] != OK, "位置の鍵がかかったレイヤーは、包まなかった")
check(run_get(img, [], scope="target")[0] != OK, "レイヤーを選ばずに「選んだレイヤーだけ」は断った")
proc = Gimp.get_pdb().lookup_procedure(PROC)
cfg = proc.create_config()
bad_strength = True
try:
    cfg.set_property("strength", 500)
    bad_strength = cfg.get_property("strength") != 500
except Exception:
    bad_strength = True
check(bad_strength, "強さ 500 は受け付けない（-100〜100）")
check(names(img) == before, "断ったときは、何も足していない")
st, g = run_get(img, [])
check(st == OK and names(img)[0] == "調整：明るさ +20", "レイヤーを選ばないときは、いちばん上に足した")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
