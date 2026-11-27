# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-8 シームレスの確認）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, seamless

PROC = "plug-in-gpm-seamless"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "seamless"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, None
    return r.index(0), r.index(1), r.index(2), r.index(3)


def blank(w=256, h=256):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "模様", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    l.fill(Gimp.FillType.WHITE)
    return img, l


def apply(layer, op):
    f = Gimp.DrawableFilter.new(layer, op, "")
    f.update()
    layer.merge_filter(f)


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def spread(layer):
    """R の値の標準偏差（模様のくっきりさの目安）。"""
    r = pixels(layer)[0::4]
    m = sum(r) / len(r)
    return (sum((v - m) ** 2 for v in r) / len(r)) ** 0.5


def show(lr, tb, res):
    layers = {l.get_name(): l for l in res.get_layers()}
    marks = [l for n, l in layers.items() if n.startswith("差が大きい継ぎ目")][0]
    red = pixels(marks)[3::4].count(255)
    print(f"    左右の継ぎ目：平均 {lr:.1f}／上下の継ぎ目：平均 {tb:.1f}／赤い印の画素 {red}")
    return layers, red


def save(res, name):
    d = res.duplicate()
    d.flatten()
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


print("1回目：ソリッドノイズ（256x256）を、1枚だけ見て「大丈夫」と思ったとき（失敗談1）")
img, layer = blank()
apply(layer, "gegl:noise-solid")
before = hashlib.sha256(pixels(layer)).hexdigest()
st, res, lr, tb = run(img)
check(st == OK, "実行が成功した")
layers, red = show(lr, tb, res)
check((res.get_width(), res.get_height()) == (768, 768), "3×3 の新しい画像（768x768）ができた")
check(len(layers) == 3 and not layers["タイルの境目の線"].get_visible(),
      "レイヤーは3枚。境目の線は、最初は隠してある")
check(lr > 20 and red > 0, "左右の継ぎ目の差が大きく、赤い印がついた")
check(hashlib.sha256(pixels(layer)).hexdigest() == before and len(img.get_layers()) == 1,
      "元の画像は変わっていない")
save(res, "step02-seamless-before.png")
res.delete()
s0 = spread(layer)

print("2回目：GIMP の「シームレスタイル」をかけたあと（失敗談2）")
apply(layer, "gegl:tile-seamless")
st, res, lr2, tb2 = run(img)
layers, red2 = show(lr2, tb2, res)
s1 = spread(layer)
print(f"    模様のくっきりさ（R の標準偏差）：{s0:.1f} → {s1:.1f}")
check(lr2 < 2 and tb2 < 2, "継ぎ目の差の平均は 2 より小さくなった")
check(0 < red2 < red // 10, "赤い印は 1 割より少なくなったが、0 にはならなかった")
check(s1 < s0 * 0.9, "そのかわり、模様のくっきりさが 1 割以上下がった")
save(res, "step02-seamless-after.png")
res.delete()

print("3回目：しま模様で、数字だけを見て決めたとき（失敗談3）")
got = {}
for w in (256, 250):
    img2, l2 = blank(w, 64)
    stripes = b"".join((bytes([40, 40, 40, 255]) if (x // 16) % 2 else bytes([230, 230, 230, 255])) for x in range(w))
    l2.get_buffer().set(Gegl.Rectangle.new(0, 0, w, 64), "R'G'B'A u8", stripes * 64)
    l2.get_buffer().flush()
    st, res, lr3, tb3 = run(img2)
    inner = seamless.inner_mean(lambda i: bytes(l2.get_buffer().get(Gegl.Rectangle.new(i, 0, 1, 64), 1.0, "R'G'B'A u8",
                                                                     Gegl.AbyssPolicy.NONE)), w)
    edge = (w - 1) // 16 % 2
    print(f"    幅 {w}px（しま 1 本 16px）：左右の継ぎ目の平均 {lr3:.1f}（ふだんの差 {inner:.1f}）／"
          f"右端のしまの幅 {(w - 1) % 16 + 1}px → {seamless.verdict(lr3, inner)}")
    got[w] = (lr3, seamless.verdict(lr3, inner))
    save(res, f"step02-seamless-stripes-{w}.png")
    res.delete()
    img2.delete()
check(got[256] == got[250], "256px（つながる）と 250px（右端のしまが 10px で、幅がずれる）は、同じ数字・同じ判定になった")

print("4回目：透明な端と、間違った指定")
img3, l3 = blank(64, 64)
l3.fill(Gimp.FillType.TRANSPARENT)
st, res, lr4, tb4 = run(img3)
check(st == OK and lr4 == 0 and tb4 == 0, "完全に透明な端どうしは、差 0 とみなした")
res.delete()
big, _ = blank(2001, 16)
st, *_ = run(big)
check(st == ERR, "2000px より大きい画像は断った（3×3 で 6000px を超えるため）")
hidden, hl = blank(32, 32)
hl.set_visible(False)
st, *_ = run(hidden)
check(st == ERR, "見えているレイヤーがない画像は断った")
check(len(Gimp.get_images()) == 4, "断ったとき、作りかけの画像を残していない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
