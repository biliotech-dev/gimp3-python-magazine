# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-6 コンテンツに応じて縮める）。AI ではない手元の計算だけ
import os, random, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import pngio, seam
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-seam"
OK = Gimp.PDBStatusType.SUCCESS
W, H, R = 300, 200, 50


def scene():
    """ざらざらした芝生のような背景に、黒い丸（直径 101px）。"""
    rnd = random.Random(3)
    rows = []
    for y in range(H):
        line = bytearray()
        for x in range(W):
            if (x - 150) ** 2 + (y - 100) ** 2 <= R * R:
                line += bytes((30, 30, 40, 255))
            else:
                g = 160 + rnd.randint(-55, 55)
                line += bytes((g, min(255, g + 20), g, 255))
        rows.append(bytes(line))
    return rows


def pixels(image):
    layer = image.get_layers()[0]
    w, h = image.get_width(), image.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def column_dark(data, w, h, x):
    return sum(1 for y in range(h) if 0.299 * data[(y * w + x) * 4] + 0.587 * data[(y * w + x) * 4 + 1]
               + 0.114 * data[(y * w + x) * 4 + 2] < 100)


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", image.get_layers()[:1])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


src = OUT / "lawn.png"
src.write_bytes(pngio.write(W, H, 4, scene()))
img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(src)))
orig = pixels(img)
print(f"元の画像：{W}×{H}、丸の{seam.box_text(seam.dark_box(orig, W, H))}")
img.select_ellipse(Gimp.ChannelOps.REPLACE, 96, 46, 108, 108)
n_images = len(Gimp.get_images())

print("1回目：幅を 300 → 200 に（丸を選んで、守るところにする）")
st, lines, out = run(img, width=200, height=H)
for t in lines:
    print("   ", t)
d = pixels(out)
b1 = seam.dark_box(d, 200, H)
print(f"    新しい画像 {out.get_width()}×{out.get_height()}、丸の{seam.box_text(b1)}")
print(f"    （決まった列 x=100 だけを測ると {column_dark(d, 200, H, 100)}px。真ん中が x=99 に動いたため）")
check(st == OK and (out.get_width(), out.get_height()) == (200, H), "幅 200 の新しい画像を作った")
check((b1["width"], b1["height"], b1["tallest"], b1["widest"]) == (101, 101, 101, 101), "守った丸は、そのまま 101×101")
check(pixels(img) == orig and img.get_width() == W and Gimp.Selection.value(img, 150, 100) == 255,
      "元の画像と選択範囲は変えていない")
out.delete()

print("失敗 1：ふつうに「画像の拡大・縮小」で 200×200 にした")
dup = img.duplicate()
dup.scale(200, H)
dd = pixels(dup)
print(f"    丸の幅 {seam.dark_span(dd, 200, H, 100)}px、丸の高さ {column_dark(dd, 200, H, 100)}px")
check(seam.dark_span(dd, 200, H, 100) < 75, "丸が横につぶれて、たまごの形になった")
dup.delete()

print("失敗 2：守るところを決めずに、筋を抜いた")
st, lines, out2 = run(img, width=200, height=H, protect_selection=False)
print("   ", lines[1])
d2 = pixels(out2)
print(f"    丸の幅 {seam.dark_span(d2, 200, H, 100)}px")
check(st == OK and seam.dark_span(d2, 200, H, 100) < 50, "模様のない丸は目立たないとみなされ、筋が丸を通った")
out2.delete()

print("失敗 3：守るところのマスクを、画像と一緒に縮めなかった")
sel = bytes(img.get_selection().get_buffer().get(Gegl.Rectangle.new(0, 0, W, H), 1.0, "Y u8",
                                                Gegl.AbyssPolicy.NONE))
d3 = seam.carve(orig, W, H, 200, H, sel, carve_mask=False)
d3ok = seam.carve(orig, W, H, 200, H, sel)
print(f"    マスクを縮めない：丸の幅 {seam.dark_span(d3, 200, H, 100)}px／一緒に縮める：{seam.dark_span(d3ok, 200, H, 100)}px")
check(seam.dark_span(d3, 200, H, 100) < 50 and seam.dark_span(d3ok, 200, H, 100) == 101,
      "筋を抜くたびに守るところがずれ、丸が削られた")

print("2回目：高さを 200 → 150 に")
st, lines, out4 = run(img, width=W, height=150)
print("   ", lines[0])
d4 = pixels(out4)
b4 = seam.dark_box(d4, W, 150)
print(f"    丸の{seam.box_text(b4)}")
check(st == OK and (b4["width"], b4["height"]) == (101, 101), "横の筋を抜いて高さを縮め、丸は 101×101 のまま")
out4.delete()

print("3回目：できないこと")
for label, props in (("広げる（幅 400）", dict(width=400, height=H)),
                     ("半分より小さく（幅 100）", dict(width=100, height=H))):
    st, lines, _ = run(img, **props)
    print(f"    {label}：{lines[0]}")
    check(st != OK, f"{label}は断った")
big = Gimp.Image.new(3000, 2000, Gimp.ImageBaseType.RGB)
big.insert_layer(Gimp.Layer.new(big, "白", 3000, 2000, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL), None, 0)
st, lines, _ = run(big, width=2000, height=2000)
print(f"    大きな画像（3000×2000 → 2000×2000）：{lines[0]}")
check(st != OK and "先に" in lines[0], "計算が多すぎるときは、先に縮めてもらう")
big.delete()
check(len(Gimp.get_images()) == n_images, "断ったときは、新しい画像を残していない")
print("GPM-TEST-OK")
