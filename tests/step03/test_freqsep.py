# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-36 周波数分離）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, math, os, random, shutil, sys
from array import array
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, freqsep
PROC = "plug-in-gpm-freqsep"
OK = Gimp.PDBStatusType.SUCCESS
W, H = 240, 160
BASE = (220, 170, 150)
SPOT = (70, 80)          # 赤いむらの中心（広さ 14 画素ほど）
MOLE = (186, 36)         # 4×4 の濃いほくろ
HAIR = ((10, 20), (230, 8))  # 上のほうを横切る、幅 1 画素の黒い髪の毛


def run(image, layers=(), **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(layers))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def on_hair(x, y):
    (x0, y0), (x1, y1) = HAIR
    return x0 <= x <= x1 and y == round(y0 + (y1 - y0) * (x - x0) / (x1 - x0))


def skin_pixels(spot=True, texture=True, mole=True):
    rnd = random.Random(7)
    grain = [[rnd.randint(-8, 8) for _ in range(W // 3 + 1)] for _ in range(H // 3 + 1)]   # 3×3 画素の粒（毛穴のかわり）
    out = bytearray()
    for y in range(H):
        for x in range(W):
            n = grain[y // 3][x // 3] if texture else 0
            k = math.exp(-((x - SPOT[0]) ** 2 + (y - SPOT[1]) ** 2) / (2 * 14 ** 2)) if spot else 0.0
            r, g, b = BASE[0] + n, BASE[1] - 45 * k + n, BASE[2] - 35 * k + n
            if mole and MOLE[0] <= x < MOLE[0] + 4 and MOLE[1] <= y < MOLE[1] + 4:
                r, g, b = 90, 60, 50
            if mole and on_hair(x, y):
                r, g, b = 20, 15, 12
            out += bytes(int(round(v)) for v in (r, g, b))
    return bytes(out)


def photo(**kw):
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "肌", W, H, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.get_buffer().set(Gegl.Rectangle.new(0, 0, W, H), "R'G'B' u8", skin_pixels(**kw))
    layer.get_buffer().flush()
    layer.update(0, 0, W, H)
    return img, layer


def rgb(drawable, x=0, y=0, w=W, h=H):
    return bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def seen(img):
    dup = img.duplicate()
    dup.flatten()
    px = rgb(dup.get_layers()[0])
    dup.delete()
    return px


def region_g(px, x, y, w, h):
    return [px[((y + j) * W + x + i) * 3 + 1] for j in range(h) for i in range(w)]


def paint_spot(img, low):
    """低い層の、赤いむらのところを、まわりの肌の色で塗る（人が修復ブラシでするかわり）。"""
    img.select_ellipse(Gimp.ChannelOps.REPLACE, SPOT[0] - 40, SPOT[1] - 40, 80, 80)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new("#%02x%02x%02x" % BASE))
    low.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def retouch(radius):
    """分けて、低い層のむらを塗ったあとの（むらの真ん中の緑の平均、真ん中のきめのばらつき）。"""
    img, layer = photo()
    st, lines = run(img, [layer], preview=False, radius=radius)
    group = img.get_layers()[0]
    low = [l for l in group.get_children() if l.get_name().startswith("低い")][0]
    paint_spot(img, low)
    px = seen(img)
    img.delete()
    mid = region_g(px, SPOT[0] - 6, SPOT[1] - 6, 12, 12)
    return st, sum(mid) / len(mid), freqsep.spread(mid)


ref_tex = freqsep.spread(region_g(skin_pixels(), 140, 100, 60, 40))

print(f"1回目：肌の写真（{W}×{H}、色 #dcaa96 に ±8・3×3 画素の粒のきめ、左に赤いむら、右上に 4×4 のほくろ、上のほうに幅 1 の黒い髪の毛）。既定の「見るだけ」")
img, layer = photo()
before = hashlib.sha256(rgb(layer)).hexdigest()
st, lines = run(img, [layer])
for t in lines:
    print("    " + t)
check(st == OK and "まだ足していません" in lines[0] and len(img.get_layers()) == 1, "見るだけのときは、レイヤーを足していない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：分ける（ぼかしの大きさは目安のまま）")
st, lines = run(img, [layer], preview=False)
for t in lines:
    print("    " + t)
group = img.get_layers()[0]
kids = [(l.get_name(), l.get_mode().value_nick) for l in group.get_children()]
print(f"    いちばん上：「{group.get_name()}」、中（上から、モード）：{kids}")
print(f"    元の「肌」の画素：{'変わっていない' if hashlib.sha256(rgb(layer)).hexdigest() == before else '変わった'}")
check(st == OK and len(img.get_layers()) == 2 and [k[0] for k in kids] == ["高い周波数（きめ）", "低い周波数（色とむら）"]
      and kids[0][1] == "linear-light", "グループの中に、リニアライトの高い層と、低い層")
diff = freqsep.compare(seen(img), rgb(layer), 3)
print(f"    見えている絵と元のちがい：いちばん大きいところ {diff[0]}/255、1 を超えてちがう画素 {diff[1]} 個")
check(diff[0] <= 1 and hashlib.sha256(rgb(layer)).hexdigest() == before, "重ねると元にもどる（元のレイヤーは変えていない）")
high = group.get_children()[0]
low = group.get_children()[1]

print("3回目：ぼかしの大きさ 4（粒の 3 画素より少し大きく）で分け、低い層の赤いむらを、まわりの肌の色で塗った（人が直すかわり）")
st, g_mid, tex_mid = retouch(4.0)
orig_mid = region_g(skin_pixels(), SPOT[0] - 6, SPOT[1] - 6, 12, 12)
print(f"    むらの真ん中の緑の平均：{sum(orig_mid) / len(orig_mid):.1f} → {g_mid:.1f}（肌の色は {BASE[1]}）")
print(f"    むらの真ん中のきめのばらつき：{tex_mid:.2f}（むらのないところの元のきめは {ref_tex:.2f}）")
check(st == OK and abs(g_mid - BASE[1]) < 3 and tex_mid > ref_tex * 0.7, "むらは消え、きめは残った")

print("4回目：断る場面")
cases = []
st, lines = run(img, [group])
print(f"    グループを選んだ： {lines[0]}")
cases.append(st != OK)
st, lines = run(img, [layer, group])
print(f"    2 つ選んだ： {lines[0]}")
cases.append(st != OK)
layer.set_mode(Gimp.LayerMode.MULTIPLY)
st, lines = run(img, [layer])
print(f"    モードが「乗算」のレイヤー： {lines[0]}")
cases.append(st != OK)
layer.set_mode(Gimp.LayerMode.NORMAL)
st, lines = run(img, [layer], radius=50.0)
print(f"    ぼかしの大きさ 50： {lines[0]}")
cases.append(st != OK)
big = Gimp.Image.new(4000, 3001, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "大きい写真", 4000, 3001, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
st, lines = run(big, [bl])
print(f"    4000×3001 の写真： {lines[0]}")
cases.append(st != OK)
big.delete()
check(all(cases) and len(img.get_layers()) == 2, "5 つとも断った（レイヤーも増えていない）")

print("6回目：16 ビット整数と 32 ビット浮動小数点の写真（下に 0.00005 ずつ変わる 200 段の階調、32 ビットには明るさ 1.5 の四角）")


def fl(drawable, x=0, y=0, w=W, h=H):
    a_ = array("f")
    a_.frombytes(bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, "RGBA float", Gegl.AbyssPolicy.NONE)))
    return a_


def deep(prec, bright):
    g, gl = photo()
    g.convert_precision(prec)
    gl = g.get_layers()[0]
    if not gl.has_alpha():
        gl.add_alpha()
    ramp = array("f")
    for _ in range(10):
        for k in range(200):
            v = 0.5 + k * 0.00005
            ramp.extend((v, v, v, 1.0))
    gl.get_buffer().set(Gegl.Rectangle.new(20, 140, 200, 10), "RGBA float", ramp.tobytes())
    if bright:
        gl.get_buffer().set(Gegl.Rectangle.new(200, 60, 10, 10), "RGBA float", array("f", [1.5, 1.5, 1.5, 1.0] * 100).tobytes())
    gl.get_buffer().flush()
    gl.update(0, 0, W, H)
    st_, lines_ = run(g, [gl], preview=False, radius=4.0)
    dd = g.duplicate()
    dd.flatten()
    row = fl(dd.get_layers()[0], 20, 145, 200, 1)
    spot = fl(dd.get_layers()[0], 205, 65, 1, 1)[0]
    dd.delete()
    steps_before = len({round(v, 7) for v in fl(gl, 20, 145, 200, 1)[0::4]})
    steps_after = len({round(v, 7) for v in row[0::4]})
    g.delete()
    return st_, lines_, steps_before, steps_after, spot


st16, l16, b16, a16, _ = deep(Gimp.Precision.U16_LINEAR, False)
for t in l16[1:]:
    print("    16 ビット：" + t)
print(f"    16 ビット：階調の段の数 {b16} → 重ねたあと {a16}")
st32, l32, b32, a32, spot = deep(Gimp.Precision.FLOAT_LINEAR, True)
for t in l32[1:]:
    print("    32 ビット：" + t)
print(f"    32 ビット：階調の段の数 {b32} → 重ねたあと {a32}、明るさ 1.5 の四角 → {spot:.4f}")
check(st16 == OK and b16 == 200 and a16 >= 190 and any("小数で分けて" in t for t in l16),
      "16 ビットの写真は小数で分け、200 段の階調がほとんど残った（重ねた結果を 16 ビットにするときのまるめで、いくつかの段がとなりと同じ値になる）")
check(st32 == OK and a32 == b32 == 200 and abs(spot - 1.5) < 0.01, "32 ビット浮動小数点の写真は、200 段の階調も、1.0 を超える明るさも残った")

print("失敗 1：GIMP のレイヤーモード「微粒取り出し」で高い層を作り、「微粒結合」で重ねた（8 ビットの画像）")
t = img.duplicate()
tl = t.get_layers()[1]
for l in t.get_layers()[:1]:
    t.remove_layer(l)
lo = Gimp.Layer.new_from_drawable(tl, t)
t.insert_layer(lo, None, 0)
f = Gimp.DrawableFilter.new(lo, "gegl:gaussian-blur", "低い")
c = f.get_config()
c.set_property("std-dev-x", 2.0)
c.set_property("std-dev-y", 2.0)
c.set_property("abyss-policy", "clamp")
lo.merge_filter(f)
hi = Gimp.Layer.new_from_drawable(tl, t)
t.insert_layer(hi, None, 0)
lo2 = Gimp.Layer.new_from_drawable(lo, t)
t.insert_layer(lo2, None, 0)
lo2.set_mode(Gimp.LayerMode.GRAIN_EXTRACT)
hi = t.merge_down(lo2, Gimp.MergeType.EXPAND_AS_NECESSARY)
hi.set_mode(Gimp.LayerMode.GRAIN_MERGE)
tl.set_visible(False)
d1 = freqsep.compare(seen(t), rgb(layer), 3)
hp = rgb(hi)
print(f"    見えている絵と元のちがい：いちばん大きいところ {d1[0]}/255、1 を超えてちがう画素 {d1[1]} 個")
hx, hy = 120, round(HAIR[0][1] + (HAIR[1][1] - HAIR[0][1]) * 110 / 220)
hair_hi = hp[(hy * W + hx) * 3:(hy * W + hx) * 3 + 3]
print(f"    髪の毛のところの高い層：#{hair_hi.hex()}（このツールの高い層は #{rgb(high, hx, hy, 1, 1).hex()}）")
t.delete()
check(d1[0] > 1, "重ねても元にもどらなかった")


def grain_try(prec):
    """同じ手順を、精度を変えた画像で（くらべるのも小数で）。"""
    g, gl = photo()
    g.convert_precision(prec)
    gl = g.get_layers()[0]
    want = fl(gl)
    lo = Gimp.Layer.new_from_drawable(gl, g)
    g.insert_layer(lo, None, 0)
    f = Gimp.DrawableFilter.new(lo, "gegl:gaussian-blur", "低い")
    c = f.get_config()
    c.set_property("std-dev-x", 2.0)
    c.set_property("std-dev-y", 2.0)
    c.set_property("abyss-policy", "clamp")
    lo.merge_filter(f)
    hi = Gimp.Layer.new_from_drawable(gl, g)
    g.insert_layer(hi, None, 0)
    lo2 = Gimp.Layer.new_from_drawable(lo, g)
    g.insert_layer(lo2, None, 0)
    lo2.set_mode(Gimp.LayerMode.GRAIN_EXTRACT)
    hi = g.merge_down(lo2, Gimp.MergeType.EXPAND_AS_NECESSARY)
    hi.set_mode(Gimp.LayerMode.GRAIN_MERGE)
    gl.set_visible(False)
    dd = g.duplicate()
    dd.flatten()
    got = fl(dd.get_layers()[0])
    dd.delete()
    g.delete()
    return freqsep.compare_floats(got, want)


for prec in (Gimp.Precision.U16_LINEAR, Gimp.Precision.FLOAT_LINEAR):
    worst, bad = grain_try(prec)
    print(f"    同じ手順を {freqsep.precision_label(prec.value_nick)} の画像で（リニアの小数でくらべた）：いちばん大きいところ {worst:.3g}/255、1/255 を超えてちがう画素 {bad} 個")
    if prec == Gimp.Precision.U16_LINEAR:
        g16 = bad
    else:
        g32 = bad
check(g16 > 0 and g32 == 0, "16 ビット整数でも元にもどらない。32 ビット浮動小数点では、もどった")

print("失敗 2：ぼかしを小さくしすぎた（1）")
st, g1, tex1 = retouch(1.0)
print(f"    むらの真ん中の緑の平均：{g1:.1f}、きめのばらつき：{tex1:.2f}（元のきめは {ref_tex:.2f}）")
check(st == OK and tex1 < ref_tex * 0.7, "低い層にきめが残り、むらといっしょに、きめまで塗りつぶした")

print("失敗 3：ぼかしを大きくしすぎた（30）")
st, g30, tex30 = retouch(30.0)
print(f"    むらの真ん中の緑の平均：{g30:.1f}（肌の色は {BASE[1]}）、きめのばらつき：{tex30:.2f}")
check(st == OK and g30 < BASE[1] - 10, "むらが高い層に入り、低い層を塗っても赤みが残った")

print("記事の画像：左から、元・低い周波数・高い周波数・低い層のむらを塗ったあと")
panels = []
for vis in ("orig", "low", "high"):
    s = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    src = {"orig": layer, "low": low, "high": high}[vis]
    l = Gimp.Layer.new_from_drawable(src, s)
    s.insert_layer(l, None, 0)
    l.set_mode(Gimp.LayerMode.NORMAL)
    l.set_offsets(0, 0)
    s.flatten()
    panels.append(s)
paint_spot(img, low)
s = img.duplicate()
s.flatten()
panels.append(s)
sheet = Gimp.Image.new(4 * W + 50, H + 20, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(sheet, "地", 4 * W + 50, H + 20, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
for k, s in enumerate(panels):
    l = Gimp.Layer.new_from_drawable(s.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(10 + k * (W + 10), 10)
    s.delete()
sheet.flatten()
shots = OUT / "freqsep"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-freqsep.png", "png")
sheet.delete()
check((shots / "step03-freqsep.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-freqsep.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-freqsep.png")
img.delete()
print("GPM-TEST-OK")
