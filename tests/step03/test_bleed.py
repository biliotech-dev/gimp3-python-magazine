# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-53 塗り足しとトンボ）。AI は使わない
import hashlib, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import bleed as B, gimp_io
PROC = "plug-in-gpm-bleed"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("bleed")
W0, H0 = 1240, 1748                 # A6（105×148mm）を 300dpi で


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    props.setdefault("output_folder", dst)
    props.setdefault("dpi", 300)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), "", [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def paint(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def artwork():
    """A6 のポストカード：空色の地、下に緑の丘、黄色い丸、仕上がりから 5mm（59px）内側に赤い線。解像度は 72dpi のまま。"""
    img = Gimp.Image.new(W0, H0, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "絵", W0, H0, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, W0, H0)
    paint(img, l, "#7ec8e3")
    img.select_ellipse(Gimp.ChannelOps.REPLACE, -300, 1100, W0 + 600, 1300)
    paint(img, l, "#4caf50")
    img.select_ellipse(Gimp.ChannelOps.REPLACE, 420, 400, 400, 400)
    paint(img, l, "#ffd54f")
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 59, 59, W0 - 118, H0 - 118)
    img.select_rectangle(Gimp.ChannelOps.SUBTRACT, 63, 63, W0 - 126, H0 - 126)
    paint(img, l, "#e53935")
    img.set_resolution(72, 72)
    return img


def rgb(img):
    w, h = img.get_width(), img.get_height()
    return bytes(img.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def px(data, w, x, y):
    i = (y * w + x) * 3
    return "#%02x%02x%02x" % tuple(data[i:i + 3])


def first_red(data, w, y):
    for x in range(w):
        if px(data, w, x, y) == "#e53935":
            return x
    return None


art = artwork()
p = B.make_plan(W0, H0, 300, 3, "jp")
b = p.b

print("失敗 1：カンバスを広げただけ（「キャンバスサイズの変更」で 3mm ずつ）")
d = art.duplicate()
d.resize(W0 + 2 * b, H0 + 2 * b, b, b)
gimp_io.flatten_onto(d, "#ffffff")
share = B.white_share(rgb(d), d.get_width(), d.get_height(), (b, b, W0, H0))
d.delete()
print(f"    塗り足しの帯（{b}px）のうち、純白の画素 {share * 100:.0f}%")
check(share > 0.99, "広げたところは、白いままだった")

print("失敗 2：絵ごと拡大して、塗り足しの分を作った（「画像の拡大・縮小」）")
d = art.duplicate()
d.scale(W0 + 2 * b, H0 + 2 * b)
data = rgb(d)
x_red = first_red(data, d.get_width(), d.get_height() // 2)
sx, sy, left = B.naive_scale(W0, H0, b, 59)
d.delete()
print(f"    横 {sx:.4f} 倍・縦 {sy:.4f} 倍（丸が横に {(sx / sy - 1) * 100:.1f}% のびる）")
print(f"    5mm 内側の赤い線：拡大したあと左から {x_red}px → {b}px 切ると、仕上がりから {x_red - b}px（{B.px_mm(x_red - b, 300):.1f}mm）")
check(x_red is not None and x_red - b < 59 and sx > sy, "仕上がりから 5mm に置いた線が、5mm より外に寄り、丸もゆがんだ")

print("失敗 3：画像についている解像度（72dpi）で mm を px に直した")
img_dpi = art.get_resolution()[1]
print(f"    画像の解像度 {img_dpi:g}dpi：3mm ＝ {B.mm_px(3, img_dpi)}px（300dpi で印刷すると {B.px_mm(B.mm_px(3, img_dpi), 300):.2f}mm）")
print(f"    印刷所の指定 300dpi：3mm ＝ {B.mm_px(3, 300)}px")
check(B.mm_px(3, img_dpi) < B.mm_px(3, 300) // 3, "72dpi で直すと、塗り足しが 1mm に満たなかった")

before = hashlib.sha256(rgb(art)).hexdigest()
n0 = len(art.get_layers())

print("1回目：見るだけ（300dpi・3mm・鏡うつし・トンボあり）")
names0 = sorted(q.name for q in dst.iterdir())
st, name, lines = run(art)
for l in lines:
    print("   ", l)
check(st == OK and name == "" and sorted(q.name for q in dst.iterdir()) == names0, "見るだけでは、何も書き出さなかった")
check(any("画像の解像度は 72dpi ですが" in l for l in lines), "画像の解像度と、選んだ解像度のちがいを知らせた")

print("2回目：作って書き出す")
st, name, lines = run(art, mode="write")
print("   ", lines[-1])
out = load(dst / name)
OW, OH = out.get_width(), out.get_height()
data = rgb(out)
corner = px(data, OW, p.m + 2, p.m + 2)                    # 塗り足しの左上（鏡うつしなら空色）
band = px(data, OW, p.m + b // 2, p.m + 400)                # 左の塗り足しの帯
inner = px(data, OW, 5, p.m + b)                            # 左上の内トンボ（横の線）
outer = px(data, OW, 5, p.m)                                # 左上の外トンボ
gap = px(data, OW, 5, p.m + b // 2)                         # 2 本の線のあいだ（白）
print(f"    {name}：{OW}×{OH}・解像度 {out.get_resolution()[1]:g}dpi")
print(f"    塗り足しの左上 {corner}・左の帯 {band}・内トンボ {inner}・外トンボ {outer}・2 本のあいだ {gap}")
check(st == OK and (OW, OH) == (p.W, p.H) and corner == "#7ec8e3" and band == "#7ec8e3", "塗り足しは、絵の端を折り返した色になった")
check(inner == "#000000" and outer == "#000000" and gap == "#ffffff", "内トンボと外トンボを、塗り足しの外の余白に描いた")
check(round(out.get_resolution()[1]) == 300, "新しい画像に 300dpi を入れた")
x_red = first_red(data, OW, OH // 2)
print(f"    5mm 内側の赤い線：仕上がりから {x_red - p.m - b}px（{B.px_mm(x_red - p.m - b, 300):.1f}mm）")
check(x_red - p.m - b == 59, "絵は拡大していない（赤い線は仕上がりから 59px のまま）")
out.delete()
check(hashlib.sha256(rgb(art)).hexdigest() == before and len(art.get_layers()) == n0, "開いている画像は変えていない")

print("3回目：1 色でぬる・トンボなし")
st, name3, lines = run(art, mode="write", fill="color", fill_color="#7EC8E3", marks="none", name="塗り足しだけ")
o3 = load(dst / name3)
print(f"    {name3}：{o3.get_width()}×{o3.get_height()}")
check(st == OK and (o3.get_width(), o3.get_height()) == (W0 + 2 * b, H0 + 2 * b), "トンボなしなら、仕上がり＋塗り足しの大きさ")
o3.delete()

print("4回目：同じ名前でもう 1 回")
first = (dst / name).read_bytes()
st, name4, _ = run(art, mode="write")
print(f"    {name} → {name4}")
check(name4 == "入稿用 (2).png" and (dst / name).read_bytes() == first, "上書きせず、別の名前にした")

print("5回目：断る場面")
tiny = Gimp.Image.new(30, 30, Gimp.ImageBaseType.RGB)
tl = Gimp.Layer.new(tiny, "小", 30, 30, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
tiny.insert_layer(tl, None, 0)
cases = {
    "大きすぎる仕上がり（9000×9000px・1200dpi で 10mm）": (None, dict(dpi=1200, bleed_mm=10)),
    "小さすぎる絵（30×30px・1200dpi）": (tiny, dict(dpi=1200)),
    "色の書き方": (art, dict(fill="color", fill_color="white")),
}
res = []
big = Gimp.Image.new(9000, 9000, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "大", 9000, 9000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
for label, (im, props) in cases.items():
    im = im or big
    st, _n, lines = run(im, mode="write", **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
tiny.delete()
big.delete()
check(all(res) and sorted(q.name for q in dst.iterdir()) == ["入稿用 (2).png", "入稿用.png", "塗り足しだけ.png"],
      "3 つとも断り、何も書き出さなかった")

print("6回目：名前に「../」を入れる")
st, name6, _ = run(art, mode="write", name="../外")
print(f"    ../外 → {name6}")
check(st == OK and (dst / name6).is_file() and not (dst.parent / "外.png").exists(), "保存先のフォルダの外には書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    im = load(dst / "入稿用.png")
    corner_img = im.duplicate()
    im.scale(im.get_width() // 2, im.get_height() // 2)
    gimp_io.export_image(im, save / "step03-bleed.png", "png")
    corner_img.crop(240, 240, 0, 0)
    Gimp.context_push()
    Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
    corner_img.scale(720, 720)
    Gimp.context_pop()
    gimp_io.export_image(corner_img, save / "step03-bleed-corner.png", "png")
    im.delete()
    corner_img.delete()
art.delete()
print("GPM-TEST-OK")
