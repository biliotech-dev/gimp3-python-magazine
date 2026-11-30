# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-10 カラーの適用）。AI ではない手元の計算だけ
import os, random, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import colormatch as C
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-colormatch"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"
W, H = 160, 120
CARD = (20, 80, 24, 24)


def make(img, name, data, x, w=W, h=H):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    layer.set_offsets(x, 0)
    return layer


def target():
    """昼の写真の代わり：上が水色の空、下が緑の芝生、左下に灰色のカード。"""
    rnd = random.Random(5)
    out = bytearray()
    for y in range(H):
        for x in range(W):
            n = rnd.randint(-12, 12)
            if CARD[0] <= x < CARD[0] + CARD[2] and CARD[1] <= y < CARD[1] + CARD[3]:
                c = (128, 128, 128)
            elif y < 60:
                c = (150 + n, 190 + n, 230 + n)
            else:
                c = (90 + n, 140 + n, 70 + n)
            out += bytes(max(0, min(255, v)) for v in c) + b"\xff"
    return bytes(out)


def reference(cut=False):
    """夕方の写真の代わり：左 6 割が青い空、右 4 割が夕日の当たったオレンジの壁。cut なら空を透明（色は黒）に。"""
    rnd = random.Random(6)
    out = bytearray()
    for y in range(H):
        for x in range(W):
            n = rnd.randint(-15, 15)
            if x < 96:
                out += b"\x00\x00\x00\x00" if cut else bytes(max(0, min(255, v)) for v in (60 + n, 90 + n, 170 + n)) + b"\xff"
            else:
                out += bytes(max(0, min(255, v)) for v in (220 + n, 140 + n, 80 + n)) + b"\xff"
    return bytes(out)


def plate():
    """看板の代わり：赤 1 色（R だけ ±1 のゆらぎ）。"""
    rnd = random.Random(7)
    return bytes(c for _ in range(W * H) for c in (200 + rnd.choice((-1, 0, 1)), 30, 30, 255))


def read(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, layer.get_width(), layer.get_height()), 1.0, FMT,
                                        Gegl.AbyssPolicy.NONE))


ALL = [True] * (W * H)
CARDR = [CARD[0] + 4 <= x < CARD[0] + CARD[2] - 4 and CARD[1] + 4 <= y < CARD[1] + CARD[3] - 4
         for y in range(H) for x in range(W)]
WARM = [x >= 100 for y in range(H) for x in range(W)]


def lab(t):
    return f"L* {t[0]}・a* {t[1]}・b* {t[2]}"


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
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


img = Gimp.Image.new(2 * W, H, Gimp.ImageBaseType.RGB)
tl = make(img, "昼の写真", target(), 0)
rl = make(img, "夕方の写真", reference(), W)
orig = read(tl)
print(f"昼の写真：全体 {lab(C.chroma(orig, ALL))}、灰色のカード {lab(C.chroma(orig, CARDR))}")
r0 = read(rl)
print(f"夕方の写真：全体 {lab(C.chroma(r0, ALL))}、右のオレンジの壁 {lab(C.chroma(r0, WARM))}")

print("1回目：夕方の写真の、オレンジの壁だけを選んで、最初の値（強さ 0.8）で合わせる")
img.select_rectangle(Gimp.ChannelOps.REPLACE, W + 100, 0, 60, H)
st, lines, res = run(img, tl, reference=rl)
for t in lines:
    print("   ", t)
o1 = read(res)
m1, c1 = C.chroma(o1, ALL), C.chroma(o1, CARDR)
print(f"    結果：全体 {lab(m1)}、灰色のカード {lab(c1)}")
check(st == OK and res.get_name() == "昼の写真（カラーの適用）", "すぐ上に、色を合わせた複製を足した")
check(m1[2] > 25 and c1[2] > 25, "全体もカードも、夕日の黄色み（b* が 25 より大きい）になった")
check(read(tl) == orig, "元のレイヤーは変えていない")
img.remove_layer(res)

print("2回目：断る場面")
n = len(img.get_layers())
st, lines, _ = run(img, tl, reference=tl)
print("    参照と同じレイヤー：", lines[0])
check(st != OK, "参照と同じレイヤーは断った")
text = Gimp.TextLayer.new(img, "文字", Gimp.Font.get_by_name("Sans-serif"), 20.0, Gimp.Unit.pixel())
img.insert_layer(text, None, 0)
st, lines, _ = run(img, text, reference=rl)
print("    文字レイヤー：", lines[0])
check(st != OK, "文字レイヤーは断った")
img.remove_layer(text)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, lines, _ = run(img, group, reference=rl)
print("    レイヤーグループ：", lines[0])
check(st != OK, "レイヤーグループは断った")
st, lines, _ = run(img, tl, reference=group)
print("    参照がレイヤーグループ：", lines[0])
check(st != OK, "参照がレイヤーグループのときも断った")
img.remove_layer(group)
big = Gimp.Layer.new(img, "大きな写真", 2100, 2000, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(big, None, 0)
st, lines, _ = run(img, big, reference=rl)
print("    大きなレイヤー：", lines[0])
check(st != OK, "400 万画素を超えるレイヤーは、読む前に断った")
img.remove_layer(big)
check(len(img.get_layers()) == n, "断ったときは、レイヤーを足していない")

print("3回目：空をレイヤーマスクで隠した参照（ステップ3-4 のツールの結果と同じ形）")
Gimp.Selection.none(img)
ml = make(img, "空を隠した夕方の写真", reference(), W)
img.select_rectangle(Gimp.ChannelOps.REPLACE, W + 100, 0, 60, H)
ml.add_mask(ml.create_mask(Gimp.AddMaskType.SELECTION))
Gimp.Selection.none(img)
mp = read(ml)
print(f"    レイヤーの画素の α：隠した空も {mp[3]}（マスクで隠しても、画素は不透明のまま）")
ignored = C.apply(orig, C.plan(C.stats(orig), C.stats(mp)), 0.8)
print(f"    マスクを見ずに合わせた結果：全体 {lab(C.chroma(ignored, ALL))}")
st, lines, res = run(img, tl, reference=ml)
for t in lines:
    print("   ", t)
o5 = read(res)
m5 = C.chroma(o5, ALL)
print(f"    結果：全体 {lab(m5)}")
check(st == OK and o5 == o1, "マスクで隠した空は数えず、壁だけを選んだ 1回目と同じ結果になった")
check(read(ml) == mp and ml.get_mask() is not None, "参照のレイヤーとマスクは変えていない")
img.remove_layer(res)
img.remove_layer(ml)

print("失敗 1：参照を選ばずに、夕方の写真の全体で合わせた")
Gimp.Selection.none(img)
st, lines, res = run(img, tl, reference=rl)
print("   ", lines[1])
o2 = read(res)
print(f"    結果：全体 {lab(C.chroma(o2, ALL))}、灰色のカード {lab(C.chroma(o2, CARDR))}")
img.remove_layer(res)

print("失敗 2：透明なところの、見えない色まで数えた（空を消した参照）")
cl = make(img, "空を消した夕方の写真", reference(cut=True), W)
cut = read(cl)
naive = C.stats(cut, skip_transparent=False)
good = C.stats(cut)
print(f"    数えた画素：見えない色まで {naive['count'][0]}・透明を除く {good['count'][0]}")
print(f"    参照の明るさ L* の平均：見えない色まで {naive['mean'][0]:.1f}・透明を除く {good['mean'][0]:.1f}")
o3 = C.apply(orig, C.plan(C.stats(orig), naive), 0.8)
print(f"    見えない色まで数えて合わせた結果：全体 {lab(C.chroma(o3, ALL))}")
st, lines, res = run(img, tl, reference=cl)
print(f"    このツール（透明を除く）：全体 {lab(C.chroma(read(res), ALL))}")
img.remove_layer(res)
img.remove_layer(cl)

print("失敗 3：1 色の看板に、ばらつきの比を抑えずに合わせた")
pl = make(img, "赤い看板", plate(), 0)
sp = C.stats(read(pl))
print("    看板のばらつき（L*・a*・b*）：" + "・".join(f"{v:.2f}" for v in sp["std"]))
k = C.plan(sp, C.stats(r0), limit=False)
print("    ばらつきの比（抑えない）：" + "・".join(f"{a:.1f}" for a, b in k))
o4 = C.apply(read(pl), k, 1.0)
print("    合わせたあとのばらつき：" + "・".join(f"{v:.1f}" for v in C.stats(o4)["std"]))
st, lines, res = run(img, pl, reference=rl, strength=1.0)
print("   ", lines[2])
print("    このツールで合わせたあとのばらつき：" + "・".join(f"{v:.1f}" for v in C.stats(read(res))["std"]))
img.delete()
print("GPM-TEST-OK")
