# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-43 スクリーントーン）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, screentone
PROC = "plug-in-gpm-screentone"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, layers, **props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", layers)
    for k, v in props.items():
        cfg.set_property(k, v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def steps(dpi=600, w=480, h=160):
    """灰色 10・30・50・70・90% の帯（左から）。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    img.set_resolution(dpi, dpi)
    gimp_io.add_rect_layer(img, None, "地", 0, 0, w, h, "#ffffff")
    for i, g in enumerate(screentone.PATCHES):
        gimp_io.add_rect_layer(img, None, f"灰色 {g}%", i * w // 5, 0, w // 5, h, screentone.gray_hex(g))
    l = img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    l.set_name("下絵")
    return img, l


def lum(img, x, y, w, h):
    d = img.duplicate()
    d.flatten()
    b = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))
    d.delete()
    return b


def blobs(b, w, h):
    """黒（128 未満）のかたまりの数（上下左右でつながったものを 1 つと数える）。"""
    seen = bytearray(w * h)
    n = 0
    for i in range(w * h):
        if b[i] < 128 and not seen[i]:
            n += 1
            stack = [i]
            seen[i] = 1
            while stack:
                j = stack.pop()
                x, y = j % w, j // w
                for k, ok in ((j - 1, x > 0), (j + 1, x < w - 1), (j - w, y > 0), (j + w, y < h - 1)):
                    if ok and b[k] < 128 and not seen[k]:
                        seen[k] = 1
                        stack.append(k)
    return n


def raw(img, layer, **props):
    """newsprint をそのままつける（失敗の見本）。"""
    f = Gimp.DrawableFilter.new(layer, "gegl:newsprint", "そのまま")
    c = f.get_config()
    for k, v in props.items():
        c.set_property(k, v)
    f.update()
    layer.append_filter(f)
    return c


def digest(l):
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                    "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


print("1回目：600dpi・60 線・45 度・丸")
img, base = steps()
before = digest(base)
st, lines = run(img, [base])
for t in lines:
    print("    " + t)
top = img.get_layers()[0]
print(f"    レイヤー：{[l.get_name() for l in img.get_layers()]}・フィルター {[f.get_name() for f in top.get_filters()]}")
check(st == OK and top.get_name() == "トーン（60 線・45 度・丸）" and img.get_layers()[1].get_name() == "下絵"
      and "網点は 10px ごと" in lines[1] and [f.get_name() for f in top.get_filters()] == [top.get_name()],
      "下絵のすぐ上に「トーン（60 線・45 度・丸）」を足し、600 ÷ 60 = 10px ごとの網点を、あとから直せるフィルターとしてつけた")
check(digest(base) == before, "もとの「下絵」の画素は変わっていない")
mid = lum(img, 2 * 96 + 8, 8, 80, 144)                   # 灰色 50% の帯の中
n50 = blobs(mid, 80, 144)
print(f"    灰色 50% の帯（80×144）の黒の割合 {screentone.black_ratio(mid) * 100:.0f}%・黒のかたまり {n50} 個・黒でも白でもない画素 {screentone.gray_count(mid)} 個")
check(60 <= n50 <= 200 and "濃さの見本" in lines[2] and "灰色 50% → 黒" in lines[2],
      "灰色 50% の帯は、たくさんの点（10px ごとなら 80×144 に約 115 個）になり、濃さの見本も出した")
check(screentone.gray_count(mid) == 0, "網点は黒と白だけで、灰色の縁はない（なめらかにしない）")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：ひし形・線、解像度の低い画像")
res = []
for sh, ang in (("diamond", 45.0), ("line", 0.0)):
    i2, b2 = steps()
    st, lines2 = run(i2, [b2], shape=sh, angle=ang)
    print("    " + lines2[1])
    res.append((st == OK, i2.get_layers()[0].get_name(), blobs(lum(i2, 2 * 96 + 8, 8, 80, 144), 80, 144)))
    i2.delete()
print(f"    灰色 50% の黒のかたまり：ひし形 {res[0][2]} 個・線 {res[1][2]} 個")
check(res[0][0] and res[1][0] and res[0][1] == "トーン（60 線・45 度・ひし形）" and res[1][2] < 30 < res[0][2],
      "ひし形は点のまま、線（0 度）は横の線になり、かたまりの数がぐっと減った")
i3, b3 = steps(dpi=150)
st, lines3 = run(i3, [b3], lpi=30)
for t in lines3[1:2] + lines3[3:]:
    print("    " + t)
check(st == OK and "5px ごと" in lines3[1] and any("150dpi" in t and "600dpi" in t and "1200dpi" in t for t in lines3)
      and any("モアレ" in t for t in lines3),
      "150dpi・30 線は 5px ごとで作り、白黒の原稿は 600dpi か 1200dpi で作ることと、あとで拡大・縮小しないことを書いた")
i3.delete()

print("3回目：断る場面")
cases = []
i4, b4 = steps(dpi=72)
n_before = len(i4.get_layers())
st, l4 = run(i4, [b4])
print(f"    72dpi・60 線： {l4[0]}")
cases.append(st != OK and len(i4.get_layers()) == n_before)
grp = Gimp.GroupLayer.new(i4, "まとめ")
i4.insert_layer(grp, None, 0)
txt = Gimp.TextLayer.new(i4, "トーン", Gimp.Font.get_by_name("Sans-serif"), 20, Gimp.Unit.pixel())
i4.insert_layer(txt, None, 0)
i4.set_resolution(600, 300)
st, l5 = run(i4, [b4])
print(f"    横 600・縦 300dpi： {l5[0]}")
cases.append(st != OK)
i4.set_resolution(600, 600)
for what, ls in (("グループ", [grp]), ("文字レイヤー", [txt]), ("2 枚を選ぶ", [b4, txt])):
    st, l5 = run(i4, ls)
    print(f"    {what}： {l5[0]}")
    cases.append(st != OK)
check(all(cases) and len(i4.get_layers()) == n_before + 2,
      "細かすぎる網点・横と縦でちがう解像度・グループ・文字レイヤー・2 枚を、5 つとも断り、レイヤーを増やさなかった")

print("4回目：左上の位置が 103px ちがう 2 枚のレイヤー（600dpi・60 線、周期 10px）")
def gray_pair():
    im = Gimp.Image.new(400, 120, Gimp.ImageBaseType.RGB)
    im.set_resolution(600, 600)
    a = gimp_io.add_rect_layer(im, None, "左", 0, 0, 200, 120, screentone.gray_hex(50))
    b = gimp_io.add_rect_layer(im, None, "右", 103, 0, 200, 120, screentone.gray_hex(50))
    return im, a, b
def alone(im, layer, x, y, w, h):
    """そのレイヤーだけを見えるようにして、画像の上の (x, y) から w×h の明るさ。"""
    d = im.duplicate()
    keep = d.get_layers()[[l.get_name() for l in im.get_layers()].index(layer.get_name())]
    for l in d.get_layers():
        l.set_visible(l == keep)
    d.flatten()
    out = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))
    d.delete()
    return out
i7, a7, b7 = gray_pair()
ra = run(i7, [a7])
rb = run(i7, [b7])
ta, tb = i7.get_layers()[2], i7.get_layers()[0]
print(f"    レイヤー：{[(l.get_name(), l.get_offsets()[1:], l.get_width()) for l in i7.get_layers()]}")
print("    " + rb[1][-2])
same = alone(i7, ta, 110, 10, 80, 100) == alone(i7, tb, 110, 10, 80, 100)
print(f"    2 枚が重なる x=110〜190 で、2 枚の網点の画素が同じ：{same}")
check(ra[0] == OK and rb[0] == OK and same and ta.get_offsets()[1:] == (0, 0) and tb.get_offsets()[1:] == (0, 0)
      and "もとの左上は 103,0" in rb[1][-2],
      "複製を画像と同じ大きさにそろえたので、103px ずれた 2 枚でも、網点の並びがぴったり重なった")
i8, a8, b8 = gray_pair()
for l in (a8, b8):
    raw(i8, l, **screentone.settings(600, 60, 45, "circle"))
r8 = [alone(i8, l, 110, 10, 80, 100) for l in (a8, b8)]
row = lambda b: "".join("#" if v < 128 else "." for v in b[40 * 80:40 * 80 + 20])
print(f"    ツールを使わずに newsprint をそのままつけると：左 {row(r8[0])}／右 {row(r8[1])}")
check(r8[0] != r8[1], "そのままつけると、網点の並びはレイヤーの左上が基準なので、2 枚の点がずれた")
i7.delete()
i8.delete()
i4.delete()

print("失敗 1：newsprint の周期（period）に、線数の 60 をそのまま入れた")
i5, b5 = steps()
raw(i5, b5, **{"color-model": "black-on-white", "pattern": "circle", "period": 60.0, "angle": 45.0})
n60 = blobs(lum(i5, 2 * 96 + 8, 8, 80, 144), 80, 144)
print(f"    灰色 50% の帯（80×144）の黒のかたまり {n60} 個（10px ごとのときは {n50} 個）")
check(n60 < n50 / 10, "周期は px なので、60px ごとの大きな点になり、点の数は 1 割にも届かなかった")
i5.delete()

print("失敗 2：newsprint を最初の値のまま使った")
i6, b6 = steps()
c6 = raw(i6, b6)
print(f"    最初の値：色 {c6.get_property('color-model')}・形 {c6.get_property('pattern')}・周期 {c6.get_property('period'):g}px・角度 {c6.get_property('angle'):g} 度")
m6 = lum(i6, 2 * 96 + 8, 8, 80, 144)
nd = blobs(m6, 80, 144)
print(f"    なめらかにする量（aa-samples）{c6.get_property('aa-samples')}・灰色 50% の帯の黒のかたまり {nd} 個・黒でも白でもない画素 {screentone.gray_count(m6)} 個")
check(c6.get_property("pattern") == "line" and c6.get_property("angle") == 75 and nd < 40,
      "最初の値は「線」の 75 度で、網点（丸）ではなく斜めの線になった")
check(c6.get_property("aa-samples") == 16 and screentone.gray_count(m6) > 1000,
      "最初の値はなめらかにするので、線の縁が灰色になった（印刷ではモアレのもと）")
i6.delete()

print("失敗 3：灰色 50% なら、網点も黒 50% になると思った")
r50 = screentone.black_ratio(lum(img, 2 * 96 + 8, 8, 80, 144))
print("    " + lines[2])
check(r50 < 0.45, f"灰色 50% の帯の黒は {r50 * 100:.0f}% で、半分にならなかった")

print("記事の画像：上が下絵（灰色 10〜90%）、下が 60 線・45 度の丸の網点（600dpi の画像を等倍で）")
sheet = Gimp.Image.new(500, 350, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(sheet, None, "地", 0, 0, 500, 350, "#ffffff")
for vis, y in ((False, 10), (True, 180)):
    d = img.duplicate()
    d.get_layers()[0].set_visible(vis)
    d.flatten()
    lay = Gimp.Layer.new_from_drawable(d.get_layers()[0], sheet)
    sheet.insert_layer(lay, None, 0)
    lay.set_offsets(10, y)
    d.delete()
sheet.flatten()
shots = OUT / "screentone_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-screentone.png", "png")
sheet.delete()
check((shots / "step03-screentone.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-screentone.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-screentone.png")
img.delete()
print("GPM-TEST-OK")
