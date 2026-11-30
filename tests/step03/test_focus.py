# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-5 ピントの合ったところを選ぶ）。AI ではない手元の計算だけ
import os, random, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import focus, gimp_io, pngio
from gi.repository import GLib
PROC = "plug-in-gpm-focus"
OK = Gimp.PDBStatusType.SUCCESS
W, H, BOX = 320, 240, (110, 70, 110, 100)


def scene(noise=0, dim=1.0, seed=1):
    """6px の市松模様。真ん中の四角だけくっきり、まわりは半径 4 でぼかした（ピントが外れた）もの。"""
    rnd = random.Random(seed)
    sharp = [230 if (x // 6 + y // 6) % 2 else 60 for y in range(H) for x in range(W)]
    soft = focus.box_mean(sharp, W, H, 4)
    bx, by, bw, bh = BOX
    out = bytearray()
    for y in range(H):
        for x in range(W):
            v = sharp[y * W + x] if bx <= x < bx + bw and by <= y < by + bh else soft[y * W + x]
            v = max(0, min(255, round(v * dim + (rnd.gauss(0, noise) if noise else 0))))
            out += bytes((v, v, v, 255))
    return bytes(out)


def as_layer(image, data, name, path, x=0, y=0):
    path.write_bytes(pngio.write(W, H, 4, [data[r * W * 4:(r + 1) * W * 4] for r in range(H)]))
    layer = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, image, Gio.File.new_for_path(str(path)))
    image.insert_layer(layer, None, 0)
    layer.set_name(name)
    layer.set_offsets(x, y)
    return layer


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
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def pct(pair):
    return f"中 {pair[0] * 100:.1f}%、外 {pair[1] * 100:.1f}%"


SEL = Gimp.Selection.value
CX, CY = BOX[0] + BOX[2] // 2, BOX[1] + BOX[3] // 2
img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
photo = as_layer(img, scene(), "写真", OUT / "photo.png")
before = [photo.get_pixel(x, y).get_rgba()[:3] for x, y in ((5, 5), (CX, CY))]

print("1回目：ピントの合ったところを選ぶ（真ん中の四角だけくっきり）")
st, lines = run(img, photo)
for t in lines:
    print("   ", t)
print(f"    選択の値：真ん中 {SEL(img, CX, CY)}、左上のぼけたところ {SEL(img, 20, 20)}")
check(st == OK and SEL(img, CX, CY) == 255 and SEL(img, 20, 20) == 0, "くっきりした四角を選び、ぼけたところは選ばなかった")
chans = [c.get_name() for c in img.get_channels()]
check("ピントの合ったところ" in chans, "選択範囲のコピーをチャンネルにも残した")
check([photo.get_pixel(x, y).get_rgba()[:3] for x, y in ((5, 5), (CX, CY))] == before, "レイヤーの画素は変えていない")

print("失敗 1：ならさず、点ごとのラプラシアンで選んだ")
d = scene()
m1 = focus.focus_mask_naive(d, W, H)
m_ok, _ = focus.focus_mask(d, W, H)
print(f"    点ごと：{pct(focus.coverage(m1, W, BOX))}、かたまり {focus.pieces(m1, W, H)} 個")
print(f"    面で見る：{pct(focus.coverage(m_ok, W, BOX))}、かたまり {focus.pieces(m_ok, W, H)} 個")
check(focus.pieces(m1, W, H) > 50 and focus.pieces(m_ok, W, H) == 1, "点ごとだと、模様の境目だけの細切れになる")

print("失敗 2：しきい値を決まった数（20）にした")
dark = scene(dim=0.15)
m2 = focus.focus_mask_fixed(dark, W, H)
print(f"    暗い写真（明るさ 15%）を決まった数で：{pct(focus.coverage(m2, W, BOX))}")
dimg = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
dl = as_layer(dimg, dark, "暗い写真", OUT / "dark.png")
st, lines = run(dimg, dl)
print("    このツールで：", lines[0], f"／真ん中 {SEL(dimg, CX, CY)}、左上 {SEL(dimg, 20, 20)}")
check(focus.coverage(m2, W, BOX)[0] == 0 and st == OK and SEL(dimg, CX, CY) == 255,
      "決まった数だと暗い写真で何も選ばれない。写真ごとに決めると選べる")
dimg.delete()

print("失敗 3：ざらついた写真（ノイズ 40）を、ならさずに調べた")
noisy = scene(noise=40)
m3 = focus.focus_mask_rough(noisy, W, H)
m3ok, _ = focus.focus_mask(noisy, W, H)
print(f"    ならさない：{pct(focus.coverage(m3, W, BOX))}")
print(f"    3×3 でならす：{pct(focus.coverage(m3ok, W, BOX))}")
check(focus.coverage(m3, W, BOX)[1] > 3 * focus.coverage(m3ok, W, BOX)[1], "ならさないと、ぼけた背景のざらつきまで選ぶ")

print("2回目：画像より小さいレイヤー（800×500 の画像の、左から 200px・上から 100px）")
big = Gimp.Image.new(800, 500, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(big, None, "台紙", 0, 0, 800, 500, "#FFFFFF")
small = as_layer(big, scene(), "写真", OUT / "photo2.png", 200, 100)
st, lines = run(big, small)
print(f"    {lines[0]}／四角の真ん中 {SEL(big, 200 + CX, 100 + CY)}、レイヤーの外 {SEL(big, 50, 50)}")
check(st == OK and SEL(big, 200 + CX, 100 + CY) == 255 and SEL(big, 50, 50) == 0, "選択範囲は、レイヤーの位置に合っている")
big.delete()

print("3回目：大きな写真（1600×1200 に拡大したもの）")
img2 = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
l2 = as_layer(img2, scene(), "写真", OUT / "photo3.png")
img2.scale(1600, 1200)
st, lines = run(img2, l2)
for t in lines:
    print("   ", t)
check(st == OK and SEL(img2, CX * 5, CY * 5) == 255 and SEL(img2, 100, 100) == 0, "長い辺 640 で調べ、画像の大きさに戻した")
img2.delete()

print("4回目：模様のない、1 色だけの写真")
flat = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(flat, None, "灰色", 0, 0, W, H, "#808080")
flat.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 30, 30)
st, lines = run(flat, flat.get_layers()[0])
print("   ", lines[0])
check(st != OK and SEL(flat, 20, 20) == 255 and SEL(flat, 100, 100) == 0, "見つからなければ断り、選択範囲は前のまま")
flat.delete()
print("GPM-TEST-OK")
