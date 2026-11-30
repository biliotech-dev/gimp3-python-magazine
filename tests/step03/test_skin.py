# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-8 肌をなめらかに）。AI ではない手元の計算だけ
import math, os, random, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, pngio, skin
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-skin"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"
W, H = 200, 150
FACE = (125, 80, 55, 65)
EYES = [(105, 65), (145, 65)]
def inside(x, y, cx, cy, rx, ry):
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1
def scene():
    """左は肌に近い色の壁（木目）。顔は肌の色に、むら（大きな波）と毛穴（細かいざらつき）。目は灰色で、瞳に白い点。"""
    rnd = random.Random(8)
    out = bytearray()
    for y in range(H):
        for x in range(W):
            if x < 50:
                g = int(12 * math.sin(x / 2.5))
                p = (215 + g, 170 + g, 140 + g)
            else:
                p = (90, 110, 140)
            if inside(x, y, *FACE):
                if y < 30:
                    n = rnd.randint(-10, 10)
                    p = (60 + n, 40 + n, 30 + n)
                elif any((x, y) == (ex + 1, ey - 1) for ex, ey in EYES):
                    p = (255, 255, 255)
                elif any(inside(x, y, ex, ey, 10, 5) for ex, ey in EYES):
                    p = (45, 45, 55)
                elif 123 <= x <= 124 and 88 <= y <= 89:
                    p = (255, 255, 255)
                else:
                    b = 14 * math.sin(x / 5) * math.sin(y / 6)
                    n = rnd.randint(-7, 7)
                    p = (int(220 + b + n), int(165 + b * 0.8 + n), int(135 + b * 0.7 + n))
            out += bytes(max(0, min(255, v)) for v in p) + b"\xff"
    return bytes(out)
def regions():
    """頬のあたり・目・壁の場所。"""
    skin, eye, wall = [], [], []
    for y in range(H):
        for x in range(W):
            cx, cy, rx, ry = FACE
            s = 100 <= x <= 150 and 85 <= y <= 125
            skin.append(s)
            eye.append(any(inside(x, y, ex, ey, 10, 5) for ex, ey in EYES))
            wall.append(4 <= x < 46 and 4 <= y < H - 4)
    return skin, eye, wall


def rows(px):
    return [px[y * W * 4:(y + 1) * W * 4] for y in range(H)]


def read(layer, x, y, w, h):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE))


def paste(base, part, x0, y0, w, h):
    """元の画素に、足したレイヤー（レイヤーマスクの白いところ）を重ねた見た目。"""
    out = bytearray(base)
    for y in range(h):
        i = ((y0 + y) * W + x0) * 4
        out[i:i + w * 4] = part[y * w * 4:(y + 1) * w * 4]
    return bytes(out)


def reds(px, region):
    return [px[i * 4] for i in range(W * H) if region[i]]


def stripes(px):
    row = [px[(75 * W + x) * 4] for x in range(8, 42)]
    return max(row) - min(row)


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


def result_view(res):
    _ok, x, y = res.get_offsets()
    return paste(orig, read(res, 0, 0, res.get_width(), res.get_height()), x, y, res.get_width(), res.get_height())


src = OUT / "face.png"
src.write_bytes(pngio.write(W, H, 4, rows(scene())))
img = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(src)))
base = img.get_layers()[0]
orig = read(base, 0, 0, W, H)
cheek, eye, wall = regions()
m0 = skin.measure(orig, W, H, cheek)
print(f"元の画像：{W}×{H}、頬のあたりの きめ {m0['texture']}・むら {m0['blotch']}、壁の木目の濃淡 {stripes(orig)}")

print("1回目：顔のまわりを楕円で選んで、最初の値（細かさ 3・ならす広さ 10・強さ 0.8）")
img.select_ellipse(Gimp.ChannelOps.REPLACE, 67, 12, 116, 136)
st, lines, res = run(img, base)
for t in lines:
    print("   ", t)
view = result_view(res)
m1 = skin.measure(view, W, H, cheek)
e1 = skin.count_diff(reds(orig, eye), reds(view, eye))
print(f"    頬のあたり：きめ {m0['texture']} → {m1['texture']}、むら {m0['blotch']} → {m1['blotch']}")
print(f"    目の {sum(eye)} 画素のうち、変わったもの {e1[0]}")
check(st == OK and res.get_offsets()[1:] == (67, 12) and res.get_mask() is not None, "選択範囲の大きさで、マスクつきのレイヤーを足した")
check(abs(m1["texture"] - m0["texture"]) <= 0.3 and m1["blotch"] < m0["blotch"] / 2, "むらは半分より小さく、きめはそのまま")
check(e1[0] == 0 and read(base, 0, 0, W, H) == orig, "目と元のレイヤーは変えていない")
img.remove_layer(res)

print("2回目：選択範囲なしで使った")
Gimp.Selection.none(img)
n = len(img.get_layers())
st, lines, res = run(img, base)
print("   ", lines[0])
check(st != OK and len(img.get_layers()) == n, "選択範囲がないときは断り、レイヤーを足さない")

print("3回目：1200×1000 の画像を全部選んだ")
big = Gimp.Image.new(1200, 1000, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "大", 1200, 1000, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
Gimp.Selection.all(big)
st, lines, res = run(big, bl)
print("   ", lines[0])
check(st != OK and len(big.get_layers()) == 1, "範囲が大きすぎるときは、読む前に断る")
big.delete()

print("4回目：青い背景だけを選んだ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 52, 2, 12, 10)
st, lines, res = run(img, base)
print("   ", lines[0])
check(st != OK and len(img.get_layers()) == n, "肌の色がないときは断り、レイヤーを足さない")

print("5回目：文字レイヤーと、レイヤーグループを選んだ")
img.select_ellipse(Gimp.ChannelOps.REPLACE, 67, 12, 116, 136)
text = Gimp.TextLayer.new(img, "顔", Gimp.Font.get_by_name("Sans-serif"), 40.0, Gimp.Unit.pixel())
img.insert_layer(text, None, 0)
st_t, lines_t, _ = run(img, text)
print("    文字レイヤー：", lines_t[0])
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st_g, lines_g, _ = run(img, group)
print("    グループ：", lines_g[0])
n2 = len(img.get_layers())
check(st_t != OK and st_g != OK and len(img.get_layers()) == n2 and read(base, 0, 0, W, H) == orig,
      "文字レイヤーとグループは断り、レイヤーを足さない")
img.remove_layer(text)
img.remove_layer(group)

print("失敗 1：選んだところに「ガウスぼかし」をかけた")
img.select_ellipse(Gimp.ChannelOps.REPLACE, 67, 12, 116, 136)
dup = base.copy()
img.insert_layer(dup, None, 0)
gimp_io.apply_filter_steps(dup, [{"op": "gegl:gaussian-blur", "title": "ぼかし", "opacity": 1.0,
                                  "values": [("std-dev-x", "double", 6.0), ("std-dev-y", "double", 6.0)]}])
bv = read(dup, 0, 0, W, H)
mb = skin.measure(bv, W, H, cheek)
eb = skin.count_diff(reds(orig, eye), reds(bv, eye))
print(f"    頬のあたり：きめ {m0['texture']} → {mb['texture']}、むら {m0['blotch']} → {mb['blotch']}")
print(f"    目の {sum(eye)} 画素のうち、変わったもの {eb[0]}（いちばん大きな違い {eb[1]}）")
img.remove_layer(dup)

print("失敗 2：細かい模様を、8 ビットのレイヤーと同じ 0〜255（128 が真ん中）に入れた")
r = [orig[i * 4] for i in range(W * H)]
lo, hi = skin.separate_8bit(r, W, H, 3)
back = skin.join_8bit(lo, hi)
d8 = skin.count_diff(r, back)
spots = [(ex + 1, ey - 1) for ex, ey in EYES]
print(f"    もとに戻すと、違う画素 {d8[0]} 個（いちばん大きな違い {d8[1]}）")
print("    瞳の白い点の赤：" + "、".join(f"{r[y * W + x]} → {back[y * W + x]}" for x, y in spots))
lo, hi = skin.separate(r, W, H, 3)
d32 = skin.count_diff(r, [int(round(lo[i] + hi[i])) for i in range(W * H)])
print(f"    このツール（模様を整数のまま持つ）：違う画素 {d32[0]} 個")

print("失敗 3：画像を全部選んで、肌の色だけで決めた")
Gimp.Selection.all(img)
st, lines, res = run(img, base)
for t in lines:
    print("   ", t)
view = result_view(res)
wm = skin.skin_mask(orig, W, H, None)
print(f"    壁の {sum(wall)} 画素のうち、肌とみなしたもの {sum(1 for i in range(W * H) if wall[i] and wm[i])}")
print(f"    壁の木目の濃淡 {stripes(orig)} → {stripes(view)}")
img.remove_layer(res)
img.delete()
print("GPM-TEST-OK")
