# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-15 ステッカーの白フチ）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, paper

PROC = "plug-in-gpm-sticker"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("sticker", ["step01/photo_gps.jpg"])


def make_art(path, dpi=300):
    """300x300 の透明な絵：ドーナツ（外 200px・穴 80px）と、右下に、かすかな影（透明度 約1割）。"""
    img = Gimp.Image.new(300, 300, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "絵", 300, 300, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new("#E04040"))
    img.select_ellipse(Gimp.ChannelOps.REPLACE, 30, 30, 200, 200)
    img.select_ellipse(Gimp.ChannelOps.SUBTRACT, 90, 90, 80, 80)
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 250, 250, 40, 40)
    Gimp.context_set_foreground(Gegl.Color.new("#000000"))
    Gimp.context_set_opacity(10.0)
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)
    img.set_resolution(dpi, dpi)
    gimp_io.export_image(img, path, "png")
    img.delete()


def run_get(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def alpha_at(layer, x, y):
    d = layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    return d[3]


def layer_named(img, name):
    return next(l for l in img.get_layers() if l.get_name() == name)


make_art(src / "donut.png")
make_art(src / "donut72.png", dpi=72)
art = load(src / "donut.png")
n_layers = len(art.get_layers())

print("0回目：白フチ 2mm・300dpi（最初の値）")
st, img = run_get(art)
b = paper.px(2.0, 300)
pad = (img.get_width() - 300) // 2
print(f"    白フチ {b}px／まわりに足した幅 {pad}px／画像 {img.get_width()} x {img.get_height()}")
print("    レイヤー:", [l.get_name() for l in img.get_layers()])
check(st == OK and [l.get_name() for l in img.get_layers()] == ["絵", "白フチ"], "絵の下に、白フチのレイヤー")
check(img.get_width() == 300 + 2 * pad and pad > b, "白フチが切れないよう、まわりを広げた")
edge = layer_named(img, "白フチ")
cx = 130 + pad                                 # ドーナツの中心（元の絵で 130,130）
r_out = 100
near, far = alpha_at(edge, cx + r_out + b - 3, cx), alpha_at(edge, cx + r_out + b + 3, cx)
diag = alpha_at(edge, cx + int((r_out + b - 3) / 1.4142), cx + int((r_out + b - 3) / 1.4142))
print(f"    外のふちから {b - 3}px：{near}／{b + 3}px：{far}／斜め {b - 3}px：{diag}")
check(near == 255 and far == 0 and diag == 255, "フチは、絵のふちから同じ幅（斜めも丸く）")
check(alpha_at(edge, cx, cx) == 255, "ドーナツの穴は、白で埋まった（最初の値）")
shadow = alpha_at(edge, 250 + pad - b // 2, 270 + pad)
print(f"    かすかな影のとなり：{shadow}")
check(shadow == 0, "かすかな影（しきい値より薄い）には、フチをつけなかった")
check(len(art.get_layers()) == n_layers and art.get_width() == 300, "開いている画像は変わっていない")
img.delete()

print("1回目：しきい値 1（少しでも色があれば形に入れる）・穴を埋めない")
st, img = run_get(art, alpha_threshold=1, fill_holes=False)
edge = layer_named(img, "白フチ")
img.select_item(Gimp.ChannelOps.REPLACE, edge)
ok, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
Gimp.Selection.none(img)
print(f"    白フチの範囲：{x1},{y1}〜{x2},{y2}")
check(x2 > 290 + pad, "しきい値 1 では、かすかな影のまわりにもフチがついた")
check(alpha_at(edge, cx, cx) == 0, "穴を埋めないと、穴の真ん中は透明（穴の半径 40px ＞ フチ）")
img.delete()

print("2回目：書き出す（PNG と、切り取り線の SVG）")
st, img = run_get(art, cut_path=True, output_folder=dst)
png, svg = dst / "donut-sticker.png", dst / "donut-cut.svg"
print("    パス:", [p.get_name() for p in img.get_paths()])
check(st == OK and png.exists() and svg.exists(), "donut-sticker.png と donut-cut.svg を書き出した")
s = svg.read_text(encoding="utf-8")
w_mm = img.get_width() / 300 * 25.4
want = 'width="%gmm"' % float("%.6g" % w_mm)
print("    SVG の先頭：" + s.splitlines()[0] + "／幅の指定：" + want + " " + str(want in s))
check(s.startswith("<?xml") and "<path" in s and want in s,
      "SVG にパスがあり、幅は 300dpi の実寸（mm）")
check(b"eXIf" not in png.read_bytes() and b"tEXt" not in png.read_bytes(), "PNG に EXIF・文字の情報がない")
img.delete()
st, img = run_get(art, cut_path=True, output_folder=dst)
check((dst / "donut-sticker (2).png").exists() and (dst / "donut-cut (2).svg").exists(), "上書きせず「(2)」をつけた")
img.delete()

print("3回目：解像度 72dpi の絵")
a72 = load(src / "donut72.png")
st, img = run_get(a72)
check(st != OK, "解像度 72dpi のままでは断った（mm を px に直せない）")
st, img = run_get(a72, dpi=300)
check(st == OK and img.get_resolution()[1] == 300, "解像度を 300 と指定すれば作れて、画像も 300dpi になった")
img.delete()

print("比べるため：白い背景の写真で、そのまま形を選んで太らせる（プラグインを使わない）")
cmp_img = load(src / "photo_gps.jpg")
cl = cmp_img.get_layers()[0]
cl.add_alpha()
cmp_img.resize(1200 + 2 * pad, 800 + 2 * pad, pad, pad)
cl.resize_to_image_size()
cmp_img.select_item(Gimp.ChannelOps.REPLACE, cl)
Gimp.Selection.grow(cmp_img, b)
ok, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(cmp_img)
print(f"    形を太らせた範囲：{x1},{y1}〜{x2},{y2}（写真は {pad},{pad}〜{pad + 1200},{pad + 800}）")
check((x1, y1, x2, y2) == (pad - b, pad - b, pad + 1200 + b, pad + 800 + b), "白い背景だと、形は写真全体の四角になり、フチも四角")
cmp_img.delete()

print("比べるため：選択範囲の「シャープに」（Gimp.Selection.sharpen）の動き（プラグインは使わない）")
sh_alphas = [25, 54, 55, 77, 127, 128]
sh = Gimp.Image.new(10 * len(sh_alphas), 10, Gimp.ImageBaseType.RGB)
shl = Gimp.Layer.new(sh, "帯", 10 * len(sh_alphas), 10, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
sh.insert_layer(shl, None, 0)
sb = shl.get_buffer()
sb.set(Gegl.Rectangle.new(0, 0, 10 * len(sh_alphas), 10), "R'G'B'A u8",
       b"".join(bytes([0, 0, 0, a]) * 10 for a in sh_alphas) * 10)
sb.flush()
sh.select_item(Gimp.ChannelOps.REPLACE, shl)
Gimp.Selection.sharpen(sh)
sel = sh.get_selection().get_buffer().get(Gegl.Rectangle.new(0, 0, 10 * len(sh_alphas), 10), 1.0, "Y u8",
                                          Gegl.AbyssPolicy.NONE)
got = [sel[5 * 10 * len(sh_alphas) + i * 10 + 5] for i in range(len(sh_alphas))]
print("    透明度", sh_alphas, "→ シャープにのあと", got)
check(got == [0, 0, 255, 255, 255, 255], "シャープには、透明度 55 以上（約2割）を選んだ。しきい値は選べない")
sh.delete()

print("断る場面")
bad = OUT / "sticker" / "bad"
bad.mkdir()
photo = load(src / "photo_gps.jpg")
n_before = len(Gimp.get_images())
for image, props, why in [(photo, dict(dpi=300), "背景が透明でない写真"),
                          (art, dict(color="white"), "#RRGGBB でない色")]:
    p = dict(output_folder=bad)
    p.update(props)
    check(run_get(image, **p)[0] != OK, f"{why}は断った")
check(list(bad.iterdir()) == [] and len(Gimp.get_images()) == n_before, "断ったときは、何も書かず、画像も残さない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
