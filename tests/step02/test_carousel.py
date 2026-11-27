# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-13 Instagram のカルーセル分割）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import carousel, gimp_io

PROC = "plug-in-gpm-carousel"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "carousel"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 5)], None


def px(layer, x, y):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def small(img, name, width=1600):
    """記事の画像（縮めて保存）。"""
    d = img.duplicate()
    d.flatten()
    d.scale(width, round(img.get_height() * width / img.get_width()))
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


pano, _ = gimp_io.open_checked(FIXTURES / "step02" / "carousel" / "pano.jpg")
before = (digest(pano), pano.get_width(), pano.get_height(), len(pano.get_layers()))
small(pano, "step02-carousel-before.png")

print("1回目：最初の値のまま（4:5・枚数は自動・真ん中を切る）")
st, (prev, n, notes, saved), err = run(pano)
p = carousel.make_plan(4800, 1500)
print("   ", carousel.describe(p))
print("    切れ目（元の画像の x）：", carousel.seams(p))
print("    下見のレイヤー：", [l.get_name() for l in prev.get_layers()])
check(st == OK and n == 4 and (prev.get_width(), prev.get_height()) == (4320, 1350), "4 枚ぶん（4320x1350）の帯になった")
check(list(notes) == [], "切れず、広げもしないので、知らせはない")
guide, strip = prev.get_layers()
check(px(guide, 1080, 700)[:3] == (255, 23, 68) and px(guide, 540, 700)[3] == 0, "切れ目にだけ赤い線（別のレイヤー）")
check(saved == [], "保存先を選んでいないので、書き出さない")
small(prev, "step02-carousel-preview.png")

print("2回目：看板を選択範囲で囲む")
pano.select_rectangle(Gimp.ChannelOps.REPLACE, 2250, 600, 300, 260)
st, r, err = run(pano)
for t in r[2]:
    print("   ", t)
check(any("2 枚めと 3 枚めの間" in t for t in r[2]), "看板を、2 枚めと 3 枚めの切れ目がまたぐと知らせた")
r[0].delete()
pano.select_rectangle(Gimp.ChannelOps.REPLACE, 2250, 600, 300, 260)
st, r, err = run(pano, count=5)
q = carousel.make_plan(4800, 1500, count=5)
print("    5 枚にしたときの切れ目：", [round(s) for s in carousel.seams(q)])
check(not any("切れ目" in t for t in r[2]), "5 枚にすると、看板は切れ目にかからない")
r[0].delete()
Gimp.Selection.none(pano)

print("3回目：枚数を変える")
for c, fit in ((3, "crop"), (3, "pad"), (12, "crop")):
    st, r, err = run(pano, count=c, fit=fit)
    q = carousel.make_plan(4800, 1500, count=c, fit=fit)
    print(f"    {carousel.describe(q)}")
    for t in r[2]:
        print("     ", t)
    if fit == "pad":
        top = px(r[0].get_layers()[-1], 1620, 40)[:3]
        print(f"      上の余白：{top}")
        check(top == (255, 255, 255) and q.y == 168, "余白を足すと、上下に 168px ずつ白い余白")
        small(r[0], "step02-carousel-pad.png")
    elif c == 3:
        check(q.cut_x == 600 and any("約 25%" in t for t in r[2]), "3 枚で切ると、左右 600px ずつ切れる（約 25%）と知らせた")
    else:
        check(any("約 67%" in t for t in r[2]) and any("2.70 倍" in t for t in r[2]),
              "12 枚は、上下が大きく切れることと、広げてぼやけることを知らせた")
    r[0].delete()

print("4回目：フォルダに書き出す（メタデータなし・名前はそろえる）")
check(gimp_io.metadata_summary(pano)["gps"], "元の画像には位置情報がある")
out = OUT / "carousel_out"
out.mkdir()
st, r, err = run(pano, output_folder=out)
print("    書き出し：", list(r[3]))
check(list(r[3]) == [f"pano-0{i}.jpg" for i in range(1, 5)], "pano-01.jpg〜pano-04.jpg の 4 枚")
r[0].delete()
st, r, err = run(pano, output_folder=out)
print("    もう一度：", list(r[3]))
check(list(r[3]) == [f"pano-2-0{i}.jpg" for i in range(1, 5)], "同じ名前があるので、全部に -2 をつけた（上書きしない）")
r[0].delete()
s1, _ = gimp_io.open_checked(out / "pano-01.jpg")
s2, _ = gimp_io.open_checked(out / "pano-02.jpg")
md = gimp_io.metadata_summary(s1)
print("    書き出した JPEG のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check((s1.get_width(), s1.get_height()) == (1080, 1350), "1 枚は 1080x1350")
check(not any(md[k] for k in ("gps", "camera", "datetime", "owner_serial", "thumbnail", "xmp", "comment")),
      "書き出した JPEG に、位置情報・カメラ・撮影日時はない")
a, b = px(s1.get_layers()[0], 1079, 1300)[:3], px(s2.get_layers()[0], 0, 1300)[:3]
print(f"    1 枚めの右の端：{a}／2 枚めの左の端：{b}")
check(max(abs(i - j) for i, j in zip(a, b)) <= 4, "1 枚めの右の端と 2 枚めの左の端が、ほぼ同じ色（つながる）")
y_line = round(1400 - 1200 * 1200 / 4800) * 0.9
print(f"    斜めの線の高さ（切れ目のところ）：{y_line:.0f}px")
for img, x in ((s1, 1079), (s2, 0)):
    v = px(img.get_layers()[0], x, round(y_line))[:3]
    check(min(v) > 200, f"切れ目の{'左' if x else '右'}側で、斜めの白い線が同じ高さにある（{v}）")
s1.delete()
s2.delete()
link = OUT / "carousel_link"
link.symlink_to(out)
st, r, err = run(pano, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")

print("5回目：断るもの")
st, r, err = run(pano, count=1)
check(st == ERR, f"1 枚は断った（{err}）")
st, r, err = run(pano, fit="pad", background="white")
check(st == ERR, f"色の名前は断った（{err}）")
big = Gimp.Image.new(12001, 10, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "x", 12001, 10, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
n_images = len(Gimp.get_images())
st, r, err = run(big)
check(st == ERR and len(Gimp.get_images()) == n_images, f"幅 12001px は断り、作りかけの画像を残していない（{err}）")
check((digest(pano), pano.get_width(), pano.get_height(), len(pano.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
