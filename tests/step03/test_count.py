# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-32 数を数える）。AI ではない手元の操作だけ
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, countblob
PROC = "plug-in-gpm-count"
OK = Gimp.PDBStatusType.SUCCESS


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def fill_sel(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def dot(img, layer, color, x, y):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, 1, 1)
    fill_sel(img, layer, color)


def make_board():
    """300×200 の白い紙に、硬貨 6 枚（右の 2 枚はくっついている）・ななめの細い線・ごみ 40 個。"""
    img = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
    base = Gimp.Layer.new(img, "写真", 300, 200, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(base, None, 0)
    base.fill(Gimp.FillType.WHITE)
    for cx in (40, 90, 140, 190, 240, 262):
        img.select_ellipse(Gimp.ChannelOps.REPLACE, cx - 12, 38, 24, 24)
        fill_sel(img, base, "#202020")
    for i in range(41):
        dot(img, base, "#202020", 40 + i, 110 + i)
    for i in range(40):
        dot(img, base, "#505050", 110 + (i % 10) * 15, 110 + (i // 10) * 20)
    return img, base


print("1回目：硬貨 6 枚（右の 2 枚はくっついている）・ななめの細い線・ごみ 40 個の写真（300×200）。既定の「見るだけ」")
img, base = make_board()
st, lines = run(img)
for t in lines:
    print("    " + t)
check(st == OK and "まだ印をつけていません" in lines[0] and len(img.get_layers()) == 1, "見るだけのときは、レイヤーを足していない")
check("数えた：6 個" in lines[1] and "40 個ははずした" in lines[1] and any(l.startswith("5 番は") for l in lines),
      "6 個（硬貨 4・くっついた 2 枚・細い線）。ごみ 40 個ははずし、5 番（くっついた 2 枚）は「くっついているかも」")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "印と番号のレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：印と番号をつける（先に、左上を選んでおく）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 50, 30)
st, lines = run(img, preview=False)
print("    " + lines[0])
top = img.get_layers()[0]
kids = [c.get_name() for c in top.get_children()] if top.is_group() else []
print(f"    いちばん上：「{top.get_name()}」 中身：{kids}")
ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
print(f"    選択範囲：({x1}, {y1})〜({x2}, {y2})・写真のレイヤーはそのまま：{img.get_layers()[1].get_name()}")
texts = [c for c in top.get_children() if isinstance(c, Gimp.TextLayer)]
t1 = [t for t in texts if t.get_text() == "1"][0]
print(f"    1 番の字：{t1.get_font().get_name()}・{t1.get_font_size()[0]:.0f} 画素・色 {t1.get_color().get_rgba()[:3]}・位置 x={t1.get_offsets()[1]}（1 番の硬貨の右はしは x=51）")
check(st == OK and top.get_name() == "カウント 6 個" and len(kids) == 8 and kids[-2:] == ["番号の札", "印"],
      "グループの中に、番号 6 つ・白い札・赤い印")
check(t1.get_offsets()[1] > 51 and t1.get_color().get_rgba()[:3] == (0.0, 0.0, 0.0), "番号は黒い字で、硬貨の外の右に置いた")
check((x1, y1, x2, y2) == (0, 0, 50, 30) and len(img.get_layers()) == 2, "選択範囲は元のまま。元のレイヤーも変えていない")

print("3回目：選択範囲で数える・黒い地の上の明るいもの")
img.remove_layer(top)
img.select_color(Gimp.ChannelOps.REPLACE, base, Gegl.Color.new("#202020"))
st, lines = run(img, mode="selection")
print("    選択範囲（色で #202020 を選んだ）： " + lines[1])
c1 = st == OK and "数えた：6 個" in lines[1]
Gimp.Selection.none(img)
night = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
nl = Gimp.Layer.new(night, "夜空", 200, 100, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
night.insert_layer(nl, None, 0)
fill_sel(night, nl, "#101030")
for cx in (40, 100, 160):
    night.select_ellipse(Gimp.ChannelOps.REPLACE, cx - 8, 42, 16, 16)
    fill_sel(night, nl, "#ffffee")
st, lines = run(night, mode="light")
print("    黒い地に白い丸 3 つ（明るいもの）： " + lines[1])
st2, lines2 = run(night, mode="dark")
print("    同じ画像を「暗いもの」で： " + lines2[1])
check(c1 and st == OK and "数えた：3 個" in lines[1] and "数えた：1 個" in lines2[1],
      "選択範囲でも 6 個。明るいものは 3 個（「暗いもの」のままだと地を 1 個と数える）")

print("4回目：断る場面")
st, lines = run(img, mode="selection")
print("    選択範囲がないのに「選択範囲」： " + lines[0])
c1 = st != OK
many = Gimp.Image.new(200, 200, Gimp.ImageBaseType.RGB)
ml = Gimp.Layer.new(many, "点", 200, 200, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
many.insert_layer(ml, None, 0)
ml.fill(Gimp.FillType.WHITE)
for y in range(0, 200, 8):
    many.select_rectangle(Gimp.ChannelOps.REPLACE, 0, y, 200, 1)
    fill_sel(many, ml, "#000000")
for x in range(0, 200, 8):
    many.select_rectangle(Gimp.ChannelOps.REPLACE, x, 0, 1, 200)
    fill_sel(many, ml, "#ffffff")
st, lines = run(many, min_area=1)
st2, lines2 = run(many, min_area=1, preview=False)
print(f"    点が 625 個の画像：見るだけ「{lines[1]}」／印をつける「{lines2[0]}」")
check(c1 and st == OK and st2 != OK and len(many.get_layers()) == 1, "選択範囲なしと、500 個を超える番号つけは断った（見るだけなら数は出す）")
many.delete()
night.delete()

print("5回目：400 万画素を超える画像（3000×2000 の白に、黒い四角 4 つ）")
big = Gimp.Image.new(3000, 2000, Gimp.ImageBaseType.RGB)
bl = Gimp.Layer.new(big, "写真", 3000, 2000, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
big.insert_layer(bl, None, 0)
bl.fill(Gimp.FillType.WHITE)
for x, y in ((300, 300), (1200, 400), (2200, 900), (800, 1400)):
    big.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, 200, 200)
    fill_sel(big, bl, "#000000")
st, lines = run(big)
for t in lines[1:]:
    print("    " + t)
st2, lines2 = run(big, preview=False, label_size=60)
top = big.get_layers()[0]
sizes = sorted({c.get_font_size()[0] for c in top.get_children() if isinstance(c, Gimp.TextLayer)})
print(f"    印をつけた：{lines2[0]}・番号の字の大きさ {sizes}（60 を指定）")
check(st == OK and "数えた：4 個" in lines[1] and "1/2 に縮めて" in lines[2], "縮めて数えても 4 個（前の版は画像全体を 1 個と数えた）")
check(st2 == OK and top.get_name() == "カウント 4 個" and sizes == [60.0], "番号の字の大きさを指定できる")
big.delete()

print("6回目：「くっついているかも」が出ない場面・まちがって出る場面（直径 24 の丸）")


def circles(spec):
    im = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
    ly = Gimp.Layer.new(im, "写真", 300, 200, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    im.insert_layer(ly, None, 0)
    ly.fill(Gimp.FillType.WHITE)
    for cx, cy, d in spec:
        im.select_ellipse(Gimp.ChannelOps.REPLACE, cx - d / 2, cy - d / 2, d, d)
        fill_sel(im, ly, "#202020")
    return im


def ratio(im):
    buf = im.get_layers()[0].get_buffer()
    g = bytes(buf.get(Gegl.Rectangle.new(0, 0, 300, 200), 1.0, "Y' u8", Gegl.AbyssPolicy.NONE))
    a = sorted(b.area for b in countblob.components(countblob.make_mask(g, 128), 300, 200))
    return max(a) / a[len(a) // 2] if len(a) >= 3 else 0


singles = [(40, 50, 24), (90, 50, 24), (140, 50, 24), (190, 50, 24)]
cases = [("くっついた 2 枚の中心の間 17", singles + [(240, 50, 24), (257, 50, 24)]),
         ("くっついた 2 枚の中心の間 16", singles + [(240, 50, 24), (256, 50, 24)]),
         ("くっついた 2 枚が 3 組だけ", [(40, 50, 24), (60, 50, 24), (130, 50, 24), (150, 50, 24), (220, 50, 24), (240, 50, 24)]),
         ("1 枚と、くっついた 2 枚", [(40, 50, 24), (130, 50, 24), (150, 50, 24)]),
         ("1 枚 4 つと、くっついていない直径 34", singles + [(250, 50, 34)])]
seen = []
for name, spec in cases:
    im = circles(spec)
    st, lines = run(im)
    warn = [l.split("（")[0] for l in lines if "1.8 倍以上" in l]
    r = ratio(im)
    rs = f"いちばん大きいものは中央値の {r:.3f} 倍" if r else "3 個より少ないので見ない"
    print(f"    {name}：{lines[1].split('（')[0]}・{rs}・知らせ {warn or 'なし'}")
    seen.append(bool(warn))
    im.delete()
check(seen == [True, False, False, False, True], "知らせは大きさだけで決めるので、出ない場面と、まちがって出る場面がある")

print("失敗 1：ごみをはずさずに数えた（はずす大きさ 1 画素）")
st, lines = run(img, min_area=1)
print("    " + lines[1])
check("数えた：46 個" in lines[1], "ごみ 40 個まで数えて、46 個になった")

print("失敗 2：上下左右の 4 方向だけでつながりを見た")
st, lines = run(img, connectivity="4")
print("    はずす大きさ 20 画素のまま： " + lines[1])
st2, lines2 = run(img, connectivity="4", min_area=1)
print("    はずす大きさ 1 画素： " + lines2[1])
check("数えた：5 個" in lines[1] and "数えた：86 個" in lines2[1],
      "ななめの線が 1 画素ずつ 41 個に分かれ、ごみとしてはずされて消えた（はずさなければ 86 個）")

print("失敗 3：くっついた 2 枚")
st, lines = run(img)
print(f"    硬貨 6 枚と線 1 本で、本当は 7 個。数えたのは {lines[1].split('：')[1].split('（')[0]}")
print("    " + [l for l in lines if l.startswith("5 番は")][0])
check("数えた：6 個" in lines[1], "くっついた 2 枚は 1 個と数えた。分けられないので、大きさで知らせる")

print("記事の画像：印と番号をつけた写真（2 倍に拡大）")
st, lines = run(img, preview=False)
flat = img.duplicate()
flat.flatten()
flat.scale(600, 400)
shots = OUT / "count_photo"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(flat, shots / "step03-count.png", "png")
flat.delete()
check(st == OK and (shots / "step03-count.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-count.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-count.png")
img.delete()
print("GPM-TEST-OK")
