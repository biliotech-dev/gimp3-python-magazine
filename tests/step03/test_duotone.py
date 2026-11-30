# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-18 ダブルトーン）。AI ではない手元の計算だけ
import os, sys, hashlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io
PROC = "plug-in-gpm-duotone"
OK = Gimp.PDBStatusType.SUCCESS
STRIPES = [("白", (255, 255, 255, 255)), ("灰色", (128, 128, 128, 255)), ("赤", (220, 40, 40, 255)),
           ("緑", (40, 220, 40, 255)), ("黒", (0, 0, 0, 255)), ("透明", (0, 0, 0, 0))]
W, H = 100 * len(STRIPES), 60


def photo():
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(img, "写真", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(lay, None, 0)
    row = b"".join(bytes(c) * 100 for _n, c in STRIPES)
    buf = lay.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, W, H), "R'G'B'A u8", row * H)
    buf.flush()
    return img, lay


def run(image, layer, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def at(layer, i, fmt="R'G'B'A u8"):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(100 * i + 50, 30, 1, 1), 1.0, fmt, Gegl.AbyssPolicy.NONE))


def digest(layer):
    return hashlib.sha256(bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, W, H), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def show(layer):
    print("    " + "・".join(f"{n} {at(layer, i)[:3] if at(layer, i)[3] else '透明'}" for i, (n, _c) in enumerate(STRIPES)))


print(f"{W}×{H} の「写真」：白・灰色・赤 (220, 40, 40)・緑 (40, 220, 40)・黒・透明 の 6 本の帯")

print("1回目：墨＋青")
img, lay = photo()
before = digest(lay)
st, lines = run(img, lay, inks="blue")
for t in lines:
    print("   ", t)
top = img.get_layers()[0]
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in img.get_layers())}")
show(top)
check(st == OK and len(img.get_layers()) == 2 and top.get_name() == "ダブルトーン（墨＋青）", "選んだレイヤーのすぐ上に、新しいレイヤーを足した")
check(digest(lay) == before and img.get_base_type() == Gimp.ImageBaseType.RGB, "元のレイヤーの画素も、画像のモード（RGB）も変えていない")
check(at(top, 0)[:3] == (255, 255, 255), "紙の白は、白のまま")
g = at(top, 1)
check(g[2] > g[0], "灰色は、青みがかった色になった")
check(at(top, 2) != at(top, 3), "赤と緑は、別の色のまま（明るさで分かれた）")
check(at(top, 5)[3] == 0, "透明なところは、透明なまま")
paths = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{paths}")
check(paths == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：墨＋好きな色（#2a7f3c）、インキ 2 の濃さ 50")
st, lines = run(img, lay, inks="custom", custom_ink="#2a7f3c", strength=50)
print("   ", lines[0])
mid = img.get_layers()[1]
show(mid)
check(st == OK and mid.get_name() == "ダブルトーン（墨＋#2a7f3c）" and at(mid, 1)[1] > at(mid, 1)[0], "好きな色でも、灰色が緑がかった")

print("3回目：断る場面")
n = len(img.get_layers())
for label, props in [("色の書き方がちがう", dict(inks="custom", custom_ink="red; rm -rf /")),
                     ("白のインキ", dict(inks="custom", custom_ink="#ffffff"))]:
    st, lines = run(img, lay, **props)
    print(f"    {label}：", lines[0])
    check(st != OK, f"{label}は断った")
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, lines = run(img, group, inks="blue")
print("    グループ：", lines[0])
check(st != OK, "グループは断った")
img.remove_layer(group)
gray_img, gray_lay = photo()
gray_img.convert_grayscale()
st, lines = run(gray_img, gray_img.get_layers()[0], inks="blue")
print("    グレースケールの画像：", lines[0])
check(st != OK, "グレースケールの画像は断った")
gray_img.delete()
big = Gimp.Image.new(8000, 6000, Gimp.ImageBaseType.RGB)
big_lay = Gimp.Layer.new(big, "大きい", 8000, 6000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(big_lay, None, 0)
st, lines = run(big, big_lay, inks="blue")
print("    8000×6000 のレイヤー：", lines[0])
check(st != OK, "大きすぎるレイヤーは、読む前に断った")
big.delete()
check(len(img.get_layers()) == n, "断ったときは、レイヤーを足していない")

print("失敗 1：青い色のレイヤーを「乗算」で重ねた")
f1, f1_lay = photo()
blue = gimp_io.add_rect_layer(f1, None, "青", 0, 0, W, H, "#1F4E8C")
blue.set_mode(Gimp.LayerMode.MULTIPLY)
flat = f1.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
show(flat)
f1.delete()

print("失敗 2：「平均」で灰色にしてから色をつけた")
for mode, name in ((Gimp.DesaturateMode.AVERAGE, "平均"), (Gimp.DesaturateMode.LUMINANCE, "輝度")):
    f2, f2_lay = photo()
    f2_lay.desaturate(mode)
    print(f"    {name}：赤 → {at(f2_lay, 2)[0]}・緑 → {at(f2_lay, 3)[0]}")
    f2.delete()

print("失敗 3：画像をグレースケールにしてから、色をつけようとした")
f3, f3_lay = photo()
f3.convert_grayscale()
Gimp.context_set_foreground(gimp_io.make_color("#1F4E8CFF"))
ink = Gimp.Layer.new(f3, "青で塗る", W, H, Gimp.ImageType.GRAYA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
f3.insert_layer(ink, None, 0)
ink.edit_fill(Gimp.FillType.FOREGROUND)
print(f"    画像のモード：{f3.get_base_type().value_nick}・青で塗ったところ：{at(ink, 0)[:3]}・元の赤：{at(f3.get_layers()[1], 2)[:3]}")
f3.delete()
print("記事の画像：手で組み立てた風景（空・太陽・丘・赤い家）を、墨＋青にした前とあと")
import math, shutil
SW, SH = 600, 400
scene = bytearray()
for y in range(SH):
    for x in range(SW):
        top = 250 + 35 * math.sin(x / 70.0)
        if (x - 450) ** 2 + (y - 90) ** 2 < 45 ** 2:
            c = (250, 210, 60)                                 # 太陽
        elif 120 <= x < 220 and 200 <= y < 300:
            c = (200, 50, 45) if y >= 230 else (120, 70, 40)   # 赤い家と、茶色の屋根
        elif y > top:
            g = int(150 - (y - top) * 0.3)
            c = (60, max(80, g), 50)                           # 緑の丘
        else:
            t = y / SH
            c = (int(70 + 120 * t), int(140 + 80 * t), int(230 - 10 * t))   # 空
        scene += bytes(c) + b"\xff"
sc = Gimp.Image.new(SW, SH, Gimp.ImageBaseType.RGB)
sl = Gimp.Layer.new(sc, "風景", SW, SH, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sc.insert_layer(sl, None, 0)
sb = sl.get_buffer()
sb.set(Gegl.Rectangle.new(0, 0, SW, SH), "R'G'B'A u8", bytes(scene))
sb.flush()
shots = OUT / "duotone_photo"
shots.mkdir(exist_ok=True)
d0 = sc.duplicate()
gimp_io.export_image(d0, shots / "step03-duotone-before.png", "png")
d0.delete()
st, lines = run(sc, sl, inks="blue")
d1 = sc.duplicate()
gimp_io.export_image(d1, shots / "step03-duotone-after.png", "png")
d1.delete()
print("   ", lines[0])
check(st == OK and (shots / "step03-duotone-after.png").exists(), "前とあとの画像を 2 枚書き出した（600×400、このツールの本当の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（例：GPM_SAVE_IMAGES=docs/images）
    for f in shots.glob("step03-duotone-*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
sc.delete()
img.delete()
print("GPM-TEST-OK")
