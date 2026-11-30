# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-19 カラールックアップ）。AI ではない手元の計算だけ
import os, sys, hashlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import cubelut, gimp_io
PROC = "plug-in-gpm-cubelut"
OK = Gimp.PDBStatusType.SUCCESS
STRIPES = [("白", (255, 255, 255, 255)), ("灰色", (128, 128, 128, 255)), ("赤", (220, 40, 40, 255)),
           ("緑", (40, 220, 40, 255)), ("青", (40, 64, 220, 255)), ("透明", (0, 0, 0, 0))]
W, H = 100 * len(STRIPES), 40
BASE = OUT / "lut"
BASE.mkdir(parents=True)


def cube_text(size, fn, title):
    n = size - 1
    rows = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                rows.append(" ".join(f"{v:.6f}" for v in fn(r / n, g / n, b / n)))
    return "\n".join(rows) + "\n"


def s_curve(x):
    return x * 0.2 + 0.8 * (3 * x * x - 2 * x * x * x)


LUTS = {
    "identity.cube": cube_text(17, lambda r, g, b: (r, g, b), "identity"),
    "warm.cube": cube_text(33, lambda r, g, b: (min(1.0, r * 1.15), g, b * 0.75), "warm"),
    "contrast.cube": cube_text(17, lambda r, g, b: (s_curve(r), s_curve(g), s_curve(b)), "contrast"),
}
for name, text in LUTS.items():
    (BASE / name).write_text(text, encoding="utf-8")


def stripes():
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(img, "写真", W, H, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(lay, None, 0)
    row = b"".join(bytes(c) * 100 for _n, c in STRIPES)
    buf = lay.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, W, H), "R'G'B'A u8", row * H)
    buf.flush()
    return img, lay


def run(image, layer, lut, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [layer])
    cfg.set_property("lut-file", Gio.File.new_for_path(str(lut)))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def at(layer, i):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(100 * i + 50, 20, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def raw(layer):
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, W, H), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def show(layer):
    print("    " + "・".join(f"{n} {at(layer, i)[:3] if at(layer, i)[3] else '透明'}" for i, (n, _c) in enumerate(STRIPES)))


print(f"{W}×{H} の「写真」：白・灰色・赤 (220, 40, 40)・緑 (40, 220, 40)・青 (40, 64, 220)・透明 の 6 本の帯")

print("1回目：何も変えない LUT（17×17×17）")
img, lay = stripes()
before = raw(lay)
st, lines = run(img, lay, BASE / "identity.cube")
for t in lines:
    print("   ", t)
top = img.get_layers()[0]
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in img.get_layers())}")
check(st == OK and len(img.get_layers()) == 2 and top.get_name() == "LUT（identity）", "選んだレイヤーのすぐ上に、新しいレイヤーを足した")
check(raw(top) == before, "何も変えない LUT では、全部の画素が元と同じ（四面体で補っても、ずれない）")
check(raw(lay) == before, "元のレイヤーは変えていない")

print("2回目：あたたかくする LUT（33×33×33）を、効き具合 60 で")
st, lines = run(img, lay, BASE / "warm.cube", opacity=60)
print("   ", lines[0])
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in img.get_layers())}")
top = img.get_layers()[1]
check(top.get_name() == "LUT（warm）", "2 つめも、選んだレイヤーのすぐ上（前に足したレイヤーの下）に足した")
show(top)
check(st == OK and abs(top.get_opacity() - 60) < 0.01, "効き具合は、レイヤーの不透明度 60 になった")
r = at(top, 2)
check(r[0] > 220 and r[2] < 40, "赤は、より赤く・青みが減った")
check(at(top, 5)[3] == 0, "透明なところは、透明なまま")
paths = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{paths}")
check(paths == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("3回目：断る場面")
n = len(img.get_layers())
good = LUTS["identity.cube"]
cases = {
    "NaN の入った LUT": good.replace("1.000000 1.000000 1.000000", "nan 1 1"),
    "1D の LUT": "LUT_1D_SIZE 4\n0 0 0\n",
    "大きさ 300 の LUT": good.replace("LUT_3D_SIZE 17", "LUT_3D_SIZE 300"),
    "行が足りない LUT": "\n".join(good.splitlines()[:-1]) + "\n",
    "知らない項目のある LUT": "EVIL 1\n" + good,
    "日本語の題名の LUT": good.replace('TITLE "identity"', 'TITLE "何も変えない"'),
    "0_5 と書いた LUT": good.replace("1.000000 1.000000 1.000000", "0_5 1 1"),
    "260 バイトの行がある LUT": good.replace("1.000000 1.000000 1.000000", "1.000000 1.000000 1.000000" + " " * 234),
}
for label, text in cases.items():
    p = BASE / f"bad-{len(os.listdir(BASE))}.cube"
    p.write_text(text, encoding="utf-8")
    st, lines = run(img, lay, p)
    print(f"    {label}：", lines[0])
    check(st != OK, f"{label}は断った")
fifo = BASE / "pipe.cube"
os.mkfifo(fifo)
st, lines = run(img, lay, fifo)
print("    名前つきパイプ：", lines[0])
check(st != OK, "名前つきパイプは、GIMP が手続きの入口で断った（止まらない。このツールの「ふつうのファイルだけ」は単体テストで確かめる）")
big = Gimp.Image.new(6000, 5000, Gimp.ImageBaseType.RGB)
big_lay = Gimp.Layer.new(big, "大きい", 6000, 5000, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(big_lay, None, 0)
st, lines = run(big, big_lay, BASE / "identity.cube")
print("    6000×5000 のレイヤー：", lines[0])
check(st != OK, "大きすぎるレイヤーは、読む前に断った")
big.delete()
check(len(img.get_layers()) == n and raw(lay) == before, "断ったときは、レイヤーを足さず、元のレイヤーも変えていない")

print("4回目：0〜1 の外の値がある LUT")
p = BASE / "over.cube"
p.write_text(cube_text(5, lambda r, g, b: (r * 1.5, g, b - 0.25), "over"), encoding="utf-8")
img2, lay2 = stripes()
st, lines = run(img2, lay2, p)
for t in lines:
    print("   ", t)
check(st == OK and lines[-1].startswith("表の中の 0〜1 の外の値") and "切って" not in lines[0],
      "0〜1 の外の値の注意は、別の行に出した")
img2.delete()

print("失敗 1：LUT の行を、青がいちばん速く変わる順だと思って読んだ")
cube = cubelut.read_file(BASE / "warm.cube")
s = cube.size
right = cubelut.lookup_fn(cube)
wrong = cubelut.lookup_fn(cube._replace(r=[cube.r[(i % s) * s * s + (i // s % s) * s + i // (s * s)] for i in range(s ** 3)],
                                        g=[cube.g[(i % s) * s * s + (i // s % s) * s + i // (s * s)] for i in range(s ** 3)],
                                        b=[cube.b[(i % s) * s * s + (i // s % s) * s + i // (s * s)] for i in range(s ** 3)]))
for rgb in ((220, 40, 40), (40, 64, 220)):
    print(f"    {rgb}：正しい順 {right(rgb)}・青が速い順 {wrong(rgb)}")

print("失敗 2：となりの格子の点の値をそのまま使った（補わなかった）")
cube = cubelut.read_file(BASE / "contrast.cube")
f = cubelut.lookup_fn(cube)
n17 = cube.size - 1


def nearest(v):
    i = round(v / 255 * n17)
    k = i + i * cube.size + i * cube.size * cube.size
    return round(cube.r[k] * 255)


lin = sorted({f((v, v, v))[0] for v in range(256)})
near = sorted({nearest(v) for v in range(256)})
print(f"    灰色 0〜255 の 256 段を通すと：補ったとき {len(lin)} 段・補わないとき {len(near)} 段")
print(f"    補わないときの 120〜135：{[nearest(v) for v in range(120, 136)]}")

print("失敗 3：明るさがまっすぐな値（RGB u8）のまま LUT に入れた")
g_img, g_lay = stripes()
lin_gray = tuple(g_lay.get_buffer().get(Gegl.Rectangle.new(150, 20, 1, 1), 1.0, "RGB u8", Gegl.AbyssPolicy.NONE))
print(f"    灰色 (128, 128, 128) を RGB u8 で読むと {lin_gray}")
print(f"    LUT に入れると：R'G'B' のまま {f((128, 128, 128))}・RGB u8 で {f(lin_gray[:3])}")
g_img.delete()
img.delete()
print("GPM-TEST-OK")
