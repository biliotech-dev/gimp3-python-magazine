# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-12 HDR に統合）。AI ではない手元の計算だけ
import os, random, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import hdrmerge as M
from gi.repository import GLib, Gegl
PROC = "plug-in-gpm-hdrmerge"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"
W, H = 240, 160
WIN = (140, 20, 80, 80)   # 窓
def radiance(shift=0):
    rnd = random.Random(3)
    out = []
    for y in range(H):
        for x in range(W):
            xs = x - shift
            if WIN[0] <= xs < WIN[0] + WIN[2] and WIN[1] <= y < WIN[1] + WIN[3]:
                # 外の景色：明るい空と木の縞
                tree = ((xs // 8) % 2 == 0) and y > 60
                c = (1.2, 1.5, 2.2) if not tree else (0.5, 0.9, 0.35)
            elif 20 <= xs < 100 and 30 <= y < 90:
                # 本棚：明るい本と暗いすきまが、10 画素ごとに入れかわる
                v = 0.30 if ((xs - 20) // 10 + (y - 30) // 20) % 2 == 0 else 0.03
                c = (v, v * 0.8, v * 0.6)
            elif y >= 110:
                # 床：暗い木目
                c = (0.10 + 0.04 * ((xs // 6) % 2), 0.06 + 0.02 * ((xs // 6) % 2), 0.03)
            else:
                # 壁：左から右へなだらかに明るくなる（0.04 → 0.5）
                v = 0.04 + 0.46 * min(max(xs, 0), W - 1) / (W - 1)
                c = (v, v * 0.95, v * 0.85)
            n = 1 + rnd.uniform(-0.03, 0.03)
            out.append(tuple(v * n for v in c))
    return out
def srgb(v):
    v = max(0.0, min(1.0, v))
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
def shot(rad, ev):
    k = 2 ** ev
    return bytes(b for c in rad for b in (*(int(srgb(v * k) * 255 + 0.5) for v in c), 255))


N = W * H


def make(img, name, data, w=W, h=H):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), FMT, data)
    buf.flush()
    return layer


def read(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, layer.get_width(), layer.get_height()), 1.0, FMT,
                                        Gegl.AbyssPolicy.NONE))


def region(px, x0, y0, w, h):
    return [sum(px[(y * W + x) * 4 + c] for c in range(3)) / 3 for y in range(y0, y0 + h) for x in range(x0, x0 + w)]


def measure(px):
    win, floor = region(px, *WIN), region(px, 10, 115, 100, 40)
    wall = [px[(100 * W + x) * 4] for x in range(W)]
    white = sum(1 for i in range(N) if max(px[i * 4:i * 4 + 3]) == 255)
    jump = max(abs(wall[i + 1] - wall[i]) for i in range(W - 1))
    return {"win": M.std(win), "winm": sum(win) / len(win), "floor": M.std(floor), "white": white, "jump": jump}


def fmt(m):
    return (f"窓のくっきり {m['win']:.1f}（明るさ {m['winm']:.0f}）・床のくっきり {m['floor']:.1f}・"
            f"真っ白 {m['white']} 画素・壁のとなりとの差 最大 {m['jump']}")


def mids(px):
    """本棚の 40 行目で、明るい本と暗いすきまの間の、中くらいの明るさの画素の数（輪郭が二重だと増える）。"""
    row = [sum(px[(40 * W + x) * 4 + c] for c in range(3)) / 3 for x in range(15, 106)]
    lo, hi = min(row), max(row)
    return sum(1 for v in row if lo + (hi - lo) * 0.25 < v < hi - (hi - lo) * 0.25)


def run(image, layers, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", layers)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


rad = radiance()
shots = {ev: shot(rad, ev) for ev in (-2, 0, 2)}
img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
names = {-2: "暗い写真（−2）", 0: "ふつうの写真（±0）", 2: "明るい写真（+2）"}
ls = {ev: make(img, names[ev], shots[ev]) for ev in (-2, 0, 2)}
print(f"窓のある部屋 {W}×{H}、明るさを 2 段ずつ変えた 3 枚")
for ev in (-2, 0, 2):
    print(f"    {names[ev]}：" + fmt(measure(shots[ev])))

print("1回目：3 枚を選んで、HDR に統合")
st, lines, res = run(img, [ls[-2], ls[0], ls[2]])
for t in lines:
    print("   ", t)
r1 = read(res)
m1 = measure(r1)
print("    結果：" + fmt(m1))
check(st == OK and img.get_layers()[0].get_name() == "HDR に統合", "いちばん上に、合成した 1 枚を足した")
check(m1["white"] == 0 and m1["win"] >= measure(shots[-2])["win"] and m1["floor"] > measure(shots[0])["floor"],
      "真っ白はなく、窓は暗い写真ほど、床はふつうの写真よりくっきり")
check(all(read(ls[ev]) == shots[ev] for ev in ls), "元のレイヤーは変えていない")
img.remove_layer(res)

print("2回目：断る場面")
n = len(img.get_layers())
st, lines, _ = run(img, [ls[0]])
print("    1 枚だけ：", lines[0])
check(st != OK, "1 枚だけは断った")
small = make(img, "小さな写真", shot(rad, 1)[:120 * 160 * 4], 120, 160)
st, lines, _ = run(img, [ls[0], small])
print("    大きさがちがう：", lines[0])
check(st != OK, "大きさのちがう写真は断った")
img.remove_layer(small)
text = Gimp.TextLayer.new(img, "文字", Gimp.Font.get_by_name("Sans-serif"), 20.0, Gimp.Unit.pixel())
img.insert_layer(text, None, 0)
st, lines, _ = run(img, [ls[0], text])
print("    文字レイヤー：", lines[0])
check(st != OK, "文字レイヤーは断った")
img.remove_layer(text)
big = [Gimp.Layer.new(img, f"大きな写真{i}", 1100, 1000, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL) for i in range(2)]
for b in big:
    img.insert_layer(b, None, 0)
st, lines, _ = run(img, big)
print("    大きなレイヤー：", lines[0])
check(st != OK, "100 万画素を超えるレイヤーは、読む前に断った")
for b in big:
    img.remove_layer(b)
moved = make(img, "手持ちで動いた明るい写真（+2）", shot(radiance(shift=5), 2))
st, lines, _ = run(img, [ls[-2], ls[0], moved])
print("    ずれた写真：", lines[0])
check(st != OK, "ずれた写真は、合成する前に断った")
for sh, nm in ((1, "1 画素"), (12, "12 画素")):
    lay = make(img, f"{nm}動いた明るい写真（+2）", shot(radiance(shift=sh), 2))
    st, lines, _ = run(img, [ls[-2], ls[0], lay])
    print(f"    {nm}ずれた写真：", lines[0])
    check(st != OK and (("横に +1・縦に +0 画素" in lines[0]) if sh == 1 else ("6 画素以上" in lines[0])),
          "探す範囲を超えるずれは、「6 画素以上」と書いて断った" if sh == 12 else "1 画素のずれも見つけて断った")
    img.remove_layer(lay)
check(len(img.get_layers()) == n + 1, "断ったときは、レイヤーを足していない")

print("失敗 1：3 枚を、レイヤーの不透明度で平均した")
for ev, op in ((-2, 100.0), (0, 50.0), (2, 33.3)):
    ls[ev].set_opacity(op)
moved.set_visible(False)
flat = Gimp.Layer.new_from_visible(img, img, "平均")
img.insert_layer(flat, None, 0)
pa = read(flat)
print("    結果：" + fmt(measure(pa)))
img.remove_layer(flat)
for ev in ls:
    ls[ev].set_opacity(100.0)

print("失敗 2：重みを、画素ごとにそのまま使って混ぜた")
ims = [M.to_channels(shots[ev], N) for ev in (-2, 0, 2)]
pn = M.to_bytes(M.fuse(ims, W, H, pyramid=False), N)
print("    結果：" + fmt(measure(pn)))
wall = [pn[(100 * W + x) * 4] for x in range(W)]
j = max(range(W - 1), key=lambda i: abs(wall[i + 1] - wall[i]))
print(f"    壁の 100 行目、x={j} と {j + 1}：{wall[j]} → {wall[j + 1]}")

print("失敗 3：手持ちで 5 画素動いた写真を、ずれを確かめずに合成した")
st, lines, res = run(img, [ls[-2], ls[0], moved], check_shift=False)
pm = read(res)
print(f"    本棚の輪郭の、中くらいの明るさの画素：ずれなし {mids(r1)} 個・ずれたまま {mids(pm)} 個")
img.remove_layer(res)
dx, dy, e, e0, edge = M.find_shift(shots[0], shot(radiance(shift=5), 2), W, H)
print(f"    このツールの確かめ：横に {-dx:+d}・縦に {-dy:+d} 画素（食いちがい：ずらさないと {e0:.3f}、ずらすと {e:.3f}）")
img.delete()
print("GPM-TEST-OK")
