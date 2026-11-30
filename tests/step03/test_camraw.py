# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-11 Camera Raw 風の補正）。AI ではない。GIMP のフィルターだけ
import os, random, sys, tempfile
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import camraw as C
from gi.repository import Gio, GLib, Gegl
PROC = "plug-in-gpm-camraw"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"
W, H = 256, 120
CARD = (200, 80, 24, 24)


def make(img, name, data, w=W, h=H):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    return layer


def scene():
    """逆光の写真の代わり：上半分は右ほど明るい空（左 150 → 右 250）、下半分は暗い人物、右下に灰色のカード。"""
    rnd = random.Random(11)
    out = bytearray()
    for y in range(H):
        for x in range(W):
            if CARD[0] <= x < CARD[0] + CARD[2] and CARD[1] <= y < CARD[1] + CARD[3]:
                c = (128, 128, 128)
            elif y < 60:
                c = (150 + x * 100 // 255, 170 + x * 80 // 255, 200 + x * 50 // 255)
            else:
                n = rnd.randint(-6, 6)
                c = (50 + n, 45 + n, 40 + n)
            out += bytes(c) + b"\xff"
    return bytes(out)


def read(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, layer.get_width(), layer.get_height()), 1.0, FMT,
                                        Gegl.AbyssPolicy.NONE))


def rendered(img, layer):
    """フィルターをかけた見た目（複製に確定して読む）。元のレイヤーは変えない。"""
    c = layer.copy()
    img.insert_layer(c, None, 0)
    c.merge_filters()
    px = read(c)
    img.remove_layer(c)
    return px


def sky_row(px, w=W):
    return [px[(30 * w + x) * 4] for x in range(w)]          # 空の 30 行目の R


def white(px, w=W):
    return sum(1 for x in range(w) if px[(30 * w + x) * 4] == 255)


def mean(px, y0, y1, x0=0, x1=60, ch=None, w=W):
    vals = [px[(y * w + x) * 4 + c] for y in range(y0, y1) for x in range(x0, x1) for c in ((ch,) if ch is not None else (0, 1, 2))]
    return sum(vals) / len(vals)


def card(px):
    return tuple(round(mean(px, CARD[1] + 4, CARD[1] + 20, CARD[0] + 4, CARD[0] + 20, ch)) for ch in range(3))


def ours(layer):
    return [f.get_name() for f in layer.get_filters()]


def run(image, layer, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    for k, v in props.items():
        cfg.set_property(k, v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def filt(layer, op, name, **props):
    f = Gimp.DrawableFilter.new(layer, op, name)
    cfg = f.get_config()
    for k, v in props.items():
        cfg.set_property(k, v)
    layer.append_filter(f)
    return f


img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
pl = make(img, "逆光の写真", scene())
orig = read(pl)
print(f"逆光の写真 {W}×{H}（8 ビット）：人物の明るさ {mean(orig, 70, 110):.1f}、空の 30 行目の段 {C.levels(sky_row(orig))}、"
      f"真っ白 {white(orig)} 画素、灰色のカード {card(orig)}")

print("1回目：色温度 +20・露光量 +1.0・白レベル −100・シャドウ +60・自然な彩度 +10")
st, lines = run(img, pl, temperature=20.0, exposure=1.0, whites=-100.0, shadows=60.0, vibrance=10.0)
for t in lines:
    print("   ", t)
r1 = rendered(img, pl)
print(f"    見た目：人物の明るさ {mean(r1, 70, 110):.1f}、空の 30 行目の段 {C.levels(sky_row(r1))}、真っ白 {white(r1)} 画素、"
      f"灰色のカード {card(r1)}")
print("    レイヤーのフィルター：" + "／".join(ours(pl)))
check(st == OK and len(ours(pl)) == 5, "フィルターを 5 つ足した")
check(read(pl) == orig, "元の画素は変えていない")
check(mean(r1, 70, 110) > mean(orig, 70, 110) + 20, "暗い人物が明るくなった")
c1 = card(r1)
check(c1[0] > c1[2], "灰色のカードが暖かい色（R が B より大きい）になった")

print("2回目：自分で足したフィルターを残したまま、露光量 +0.5 だけでもう一度かける")
filt(pl, "gegl:exposure", "私の露出", exposure=0.0)
st, lines = run(img, pl, exposure=0.5)
for t in lines:
    print("   ", t)
print("    レイヤーのフィルター：" + "／".join(ours(pl)))
check(st == OK and ours(pl) == ["GPM Camera Raw：露光量", "私の露出"] or ours(pl) == ["私の露出", "GPM Camera Raw：露光量"],
      "前の 5 つは外して 1 つに置きかえ、自分で足したフィルターは残した")

print("3回目：値を全部 0 にしてかける")
st, lines = run(img, pl)
print("   ", lines[0])
print("   ", lines[1])
check(st == OK and ours(pl) == ["私の露出"], "このツールのフィルターだけを外した")
for f in list(pl.get_filters()):
    f.delete()

print("4回目：確定しないまま XCF に保存して、開き直す")
run(img, pl, exposure=1.0, whites=-100.0)
with tempfile.TemporaryDirectory(prefix="gpm-camraw-") as d:
    path = os.path.join(d, "test.xcf")
    Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(path), None)
    img2 = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(path))
    l2 = [l for l in img2.get_layers() if l.get_name() == "逆光の写真"][0]
    print("    開き直したレイヤーのフィルター：" + "／".join(ours(l2)))
    check(ours(l2) == ours(pl) and read(l2) == orig, "フィルターも XCF に残り、画素は元のまま")
    img2.delete()
for f in list(pl.get_filters()):
    f.delete()

print("5回目：「画素に確定する」を選ぶ")
st, lines = run(img, pl, exposure=1.0, whites=-100.0, shadows=50.0, merge=True)
print("   ", lines[-1])
r4 = read(pl)
check(st == OK and ours(pl) == [] and r4 != orig, "フィルターは残さず、まとめて画素に書きこんだ")
img.remove_layer(pl)

print("6回目：断る場面")
n = len(img.get_layers())
text = Gimp.TextLayer.new(img, "文字", Gimp.Font.get_by_name("Sans-serif"), 20.0, Gimp.Unit.pixel())
img.insert_layer(text, None, 0)
st, lines = run(img, text, exposure=1.0)
print("    文字レイヤー：", lines[0])
check(st != OK and len(text.get_filters()) == 0, "文字レイヤーは断った")
img.remove_layer(text)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, lines = run(img, group, exposure=1.0)
print("    レイヤーグループ：", lines[0])
check(st != OK, "レイヤーグループは断った")
img.remove_layer(group)

print("失敗 1：露光量 −2 で暗くしすぎたので、+2 で戻した（1 つずつ確定）")
grad = bytes(v for x in range(256) for v in (x, x, x, 255)) * 8
gl = make(img, "グラデーション", grad, 256, 8)
for e in (-2.0, 2.0):
    f = Gimp.DrawableFilter.new(gl, "gegl:exposure", "露出")
    f.get_config().set_property("exposure", e)
    gl.merge_filter(f)
print(f"    明るさの段：元 {C.levels(grad[0:1024:4])} 段 → 1 つずつ確定 {C.levels(read(gl)[0:1024:4])} 段")
img.remove_layer(gl)
gl = make(img, "グラデーション", grad, 256, 8)
filt(gl, "gegl:exposure", "露出", exposure=-2.0)
filt(gl, "gegl:exposure", "露出", exposure=2.0)
print(f"    フィルターのまま重ねて、見た目を読むと {C.levels(rendered(img, gl)[0:1024:4])} 段")
img.remove_layer(gl)

print("失敗 2：露光量 +1 を確定してから、白レベル −100 で空を戻そうとした")
sl = make(img, "逆光の写真", scene())
f = Gimp.DrawableFilter.new(sl, "gegl:exposure", "露出")
f.get_config().set_property("exposure", 1.0)
sl.merge_filter(f)
a = read(sl)
print(f"    露光量 +1 を確定：空の 30 行目の段 {C.levels(sky_row(a))}、真っ白 {white(a)} 画素")
f = Gimp.DrawableFilter.new(sl, "gegl:levels", "白レベル")
f.get_config().set_property("in-high", C.white_point(-100.0))
sl.merge_filter(f)
b = read(sl)
top = max(sky_row(b))
print(f"    そのあと白レベル −100：空の 30 行目の段 {C.levels(sky_row(b))}、いちばん明るい値 {top} が {sky_row(b).count(top)} 画素")
img.remove_layer(sl)
sl = make(img, "逆光の写真", scene())
st, lines = run(img, sl, exposure=1.0, whites=-100.0)
c = rendered(img, sl)
print(f"    このツール（露光量 +1・白レベル −100 を、確定せずに重ねる）：空の 30 行目の段 {C.levels(sky_row(c))}、真っ白 {white(c)} 画素")
check(white(c) == 0 and C.levels(sky_row(c)) == C.levels(sky_row(orig)), "確定せずに重ねれば、空の段も元のまま戻った")
img.remove_layer(sl)

print("失敗 3：同じ補正を 2 回かけた（前のフィルターを外さずに足した）")
sl = make(img, "逆光の写真", scene())
for _ in range(2):
    for op, name, props in C.plan({"exposure": 1.0}):
        filt(sl, op, name, **props)
d = rendered(img, sl)
print(f"    フィルター {len(sl.get_filters())} つ、灰色のカード {card(d)}")
img.remove_layer(sl)
sl = make(img, "逆光の写真", scene())
run(img, sl, exposure=1.0)
run(img, sl, exposure=1.0)
e = rendered(img, sl)
print(f"    このツールで 2 回：フィルター {len(sl.get_filters())} つ、灰色のカード {card(e)}")
check(len(sl.get_filters()) == 1, "このツールは、2 回かけてもフィルターは 1 つ")
img.delete()
print("GPM-TEST-OK")
