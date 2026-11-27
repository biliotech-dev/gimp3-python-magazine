# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-1 スクリーンショットの注釈）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl, Babl
from gpm_core import gimp_io

PROC = "plug-in-gpm-annotate"
OK = Gimp.PDBStatusType.SUCCESS
W, H = 640, 400
src, dst = fresh_dirs("annotate")


def fill_rect(img, layer, x, y, w, h, color):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)


def make_screen():
    """640x400 の、画面の写しに見立てた画像。上に灰色の帯、青いボタン、黒い棒の「文字」の行。"""
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "画面", W, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.WHITE)
    Gimp.context_push()
    fill_rect(img, layer, 0, 0, W, 40, "#E0E0E0")
    fill_rect(img, layer, 440, 300, 160, 48, "#1E64C8")              # ボタン
    for i in range(12):                                              # 「文字」の行（メールアドレスに見立てる）
        fill_rect(img, layer, 60 + i * 14, 120, 9, 16, "#000000")
    Gimp.context_pop()
    Gimp.Selection.none(img)
    return img, layer


def pixels(drawable, x, y, w=1, h=1, fmt="R'G'B'A u8"):
    return bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, fmt, Gegl.AbyssPolicy.NONE))


def mask_bytes(img):
    return pixels(img.get_selection(), 0, 0, W, H, "Y u8")


def make_path(img, strokes, name="点"):
    p = Gimp.Path.new(img, name)
    img.insert_path(p, None, 0)
    for pts in strokes:
        flat = []
        for x, y in pts:
            flat += [x, y, x, y, x, y]
        p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, False)
    img.set_selected_paths([p])
    return p


def run_get(img, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def group_of(img):
    return [l for l in img.get_layers() if l.is_group() and l.get_name() == "GPM 注釈"]


def composite(img):
    flat = gimp_io.visible_copy(img, "png")
    try:
        return pixels(flat.get_layers()[0], 0, 0, W, H, "R'G'B' u8")
    finally:
        flat.delete()


def at(rgb, x, y):
    i = (y * W + x) * 3
    return tuple(rgb[i:i + 3])


img, base = make_screen()
n_images = len(Gimp.get_images())
before = pixels(base, 0, 0, W, H)

print("0回目：何もしないで、画面のレイヤーに直接、丸を塗る（プラグインは使わない）")
direct, dlayer = make_screen()
Gimp.context_push()
direct.select_ellipse(Gimp.ChannelOps.REPLACE, 502, 306, 36, 36)
Gimp.context_set_foreground(Gegl.Color.new("#D32F2F"))
dlayer.edit_fill(Gimp.FillType.FOREGROUND)
Gimp.context_pop()
print(f"    レイヤーの数：{len(direct.get_layers())}／丸の真ん中の画素：{tuple(pixels(dlayer, 520, 324)[:3])}")
check(len(direct.get_layers()) == 1 and tuple(pixels(dlayer, 520, 324)[:3]) == (211, 47, 47),
      "直接塗ると、丸はボタンの画素と混ざって1枚になった（あとで丸だけを動かせない）")
direct.delete()

print("1回目：番号の丸（パスの点 3 つ。1つは左上の角のすぐそば）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 50, 100, 40)    # 作業中の選択範囲
sel_before = mask_bytes(img)
make_path(img, [[(5, 5), (520, 324), (120, 128)]])
st, n = run_get(img, kind="numbers")
groups = group_of(img)
check(st == OK and n == 3 and len(groups) == 1 and img.get_layers()[0] == groups[0],
      "番号の丸を3つ、いちばん上の「GPM 注釈」グループに足した")
kids = groups[0].get_children()
names = [k.get_name() for k in kids]
print("    グループの中：", names)
check(names == ["番号 3", "番号 2", "番号 1", "番号の丸 1〜3"], "丸のレイヤーと、番号の文字のレイヤー（あとで直せる）")
circles = kids[-1]
t1 = [k for k in kids if k.get_name() == "番号 1"][0]
_, x1, y1 = t1.get_offsets()
print(f"    番号 1 の文字：位置 ({x1}, {y1})・大きさ {t1.get_width()}x{t1.get_height()}")
check(pixels(circles, 18, 18)[3] == 255 and pixels(circles, 2, 2)[3] == 0 and pixels(circles, 40, 18)[3] == 0,
      "角のそばの点（5, 5）の丸は、画像の内側（左上 0, 0・直径 36）に収めた")
print("    2つ目の丸の真ん中：", tuple(pixels(circles, 520, 324)))
check(tuple(pixels(circles, 520, 324)) == (211, 47, 47, 255), "2つ目の丸は、点（520, 324）を真ん中に、指定の赤で塗った")
check(t1.get_color().get_bytes(Babl.format("R'G'B' u8")).get_data() == bytes([255, 255, 255]),
      "赤い丸の数字は白（赤の上では、黒より白のほうがコントラスト比が大きい）")
check(pixels(base, 0, 0, W, H) == before, "画面のレイヤーの画素は変わっていない")
check(mask_bytes(img) == sel_before, "作業中の選択範囲は、元のまま")

print("2回目：続きの番号（4 から）を、黄色の丸で")
make_path(img, [[(300, 200)]], "続き")
st, n = run_get(img, kind="numbers", start=4, color="#FFD600")
kids = group_of(img)[0].get_children()
t4 = [k for k in kids if k.get_name() == "番号 4"][0]
check(st == OK and len(group_of(img)) == 1 and kids[1].get_name() == "番号の丸 4〜4",
      "同じグループに足した（グループは1つのまま）")
check(t4.get_color().get_bytes(Babl.format("R'G'B' u8")).get_data() == bytes([0, 0, 0]),
      "黄色の丸の数字は黒（黄色の上では、白より黒のほうがコントラスト比が大きい）")

print("3回目：矢印（(100, 300) から (300, 300) へ。太さ 4）")
make_path(img, [[(100, 300), (300, 300)]], "矢印の点")
st, n = run_get(img, kind="arrows", line_width=4)
arrow = [k for k in group_of(img)[0].get_children() if k.get_name() == "矢印"][0]
a = {p: pixels(arrow, *p)[3] for p in [(150, 300), (150, 306), (296, 300), (288, 305), (303, 300)]}
print("    不透明度：", ", ".join(f"{p}={v}" for p, v in a.items()))
check(st == OK and a[(150, 300)] == 255 and a[(150, 306)] == 0, "軸は太さ 4 の線（6px 離れたところは透明）")
check(a[(296, 300)] == 255 and a[(288, 305)] > 0 and a[(303, 300)] == 0,
      "先の三角は、最後の点（300, 300）で止まり、その先にははみ出さない")

print("4回目：枠（ボタンを囲む）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 430, 290, 180, 68)
sel_before = mask_bytes(img)
st, n = run_get(img, kind="frame", line_width=4)
frame = [k for k in group_of(img)[0].get_children() if k.get_name() == "枠"][0]
check(st == OK and pixels(frame, 520, 290)[3] == 255 and pixels(frame, 520, 324)[3] == 0,
      "選択範囲のふちに線を引き、中は透明のまま")
check(mask_bytes(img) == sel_before, "選択範囲は、元のまま")

print("5回目：まわりを暗く（「文字」の行を囲む）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 50, 110, 190, 36)
before_c = composite(img)
st, n = run_get(img, kind="dim", dim=50)
after_c = composite(img)
bg_o, txt_o = at(before_c, 400, 200), at(before_c, 300, 125)
print(f"    選択範囲の外の白：{at(before_c, 400, 200)} → {at(after_c, 400, 200)}")
print(f"    選択範囲の中の文字：{at(before_c, 64, 128)} → {at(after_c, 64, 128)}")
check(st == OK and at(after_c, 64, 128) == at(before_c, 64, 128) and at(after_c, 400, 200)[0] < 255,
      "選択範囲の中はそのまま、外を暗くした")
dim_layer = group_of(img)[0].get_children()[0]
print("    レイヤー名：", dim_layer.get_name())
dim_layer.set_visible(False)
check(composite(img) == before_c, "暗くしたレイヤーを隠すと、元のまま全部見える")
dim_layer.set_visible(True)
print("    合成色空間：", dim_layer.get_composite_space().value_nick)
dim_layer.set_composite_space(Gimp.LayerColorSpace.RGB_PERCEPTUAL)
perc = at(composite(img), 400, 200)
dim_layer.set_composite_space(Gimp.LayerColorSpace.AUTO)
print(f"    合成色空間を RGB (知覚的) にしたとき：{perc}")
check(dim_layer.get_composite_space() == Gimp.LayerColorSpace.AUTO and perc[0] < 140,
      "50% の黒で白が 187 になるのは、光の量（リニア）で混ぜるため。知覚的に混ぜると 128 前後になる")

print("6回目：「文字」の行を選択範囲の外に置いて、暗くして隠したつもりになる")
img2, base2 = make_screen()
img2.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 160, W, H - 160)  # 文字の行は選択範囲の外
st, n = run_get(img2, kind="dim", dim=50)
flat = gimp_io.visible_copy(img2, "png")
c2 = pixels(flat.get_layers()[0], 0, 0, W, H, "R'G'B' u8")
flat.delete()
w_ = W
txt, gap = tuple(c2[(128 * w_ + 64) * 3:(128 * w_ + 64) * 3 + 3]), tuple(c2[(128 * w_ + 71) * 3:(128 * w_ + 71) * 3 + 3])
print(f"    暗くしたあと：文字の棒 {txt}／棒のすきま {gap}")
check(st == OK and gap[0] - txt[0] > 50, "暗くしても、文字の棒とすきまの差は残る（読めてしまう）")
img2.delete()

print("7回目：蛍光ペン（黄色・乗算）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 50, 110, 190, 36)
before_c = composite(img)
st, n = run_get(img, kind="marker", color="#FFEB3B")
after_c = composite(img)
print(f"    すきまの白：{at(before_c, 71, 128)} → {at(after_c, 71, 128)}／文字の黒：{at(before_c, 64, 128)} → {at(after_c, 64, 128)}")
check(st == OK and at(after_c, 71, 128) == (255, 235, 59) and at(after_c, 64, 128) == (0, 0, 0),
      "白いところは黄色に、黒い文字は黒のまま")
group_of(img)[0].get_children()[0].set_visible(False)

print("8回目：隠す（文字の行を、不透明な灰色で塗る）")
img3, base3 = make_screen()
img3.select_rectangle(Gimp.ChannelOps.REPLACE, 50, 110, 190, 36)
st, n = run_get(img3, kind="cover", color="#808080")
check(st == OK and group_of(img3)[0].get_children()[0].get_name() == "隠す（XCF には元の画素が残る）",
      "隠すレイヤーを足した（名前にも、XCF に元が残ることを書いた）")
flat = gimp_io.visible_copy(img3, "png")
png = dst / "screen-covered.png"
gimp_io.export_image(flat, png, "png")
flat.delete()
back = load(png)
area = pixels(back.get_layers()[0], 50, 110, 190, 36, "R'G'B' u8")
print(f"    書き出した PNG の、塗ったところの色の種類：{len(set(area[i:i + 3] for i in range(0, len(area), 3)))}")
check(set(area[i:i + 3] for i in range(0, len(area), 3)) == {bytes([128, 128, 128])},
      "書き出した PNG では、塗ったところは灰色1色（文字の棒は残っていない）")
back.delete()
xcf = dst / "screen-covered.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img3, Gio.File.new_for_path(str(xcf)), None)
again = load(xcf)
inner = [l for l in again.get_layers() if l.get_name() == "画面"][0]
check(pixels(inner, 64, 128, fmt="R'G'B' u8") == bytes([0, 0, 0]),
      "XCF を開き直すと、「画面」のレイヤーに文字の棒がそのまま残っている")
kept = tuple(pixels(inner, 64, 128, fmt="R'G'B' u8"))
print(f"    XCF の「画面」レイヤー（64, 128）：{kept}")
again.delete()
img3.delete()

print("9回目：ぼかすだけでは、隠れない（プラグインは使わない。GEGL のガウスぼかし、標準偏差 8）")
img5, base5 = make_screen()
img5.select_rectangle(Gimp.ChannelOps.REPLACE, 50, 110, 190, 36)
blur = Gimp.DrawableFilter.new(base5, "gegl:gaussian-blur", "")
bcfg = blur.get_config()
bcfg.set_property("std-dev-x", 8.0)
bcfg.set_property("std-dev-y", 8.0)
base5.merge_filter(blur)
Gimp.Selection.none(img5)
area5 = pixels(base5, 50, 110, 190, 36, "R'G'B' u8")
kinds = len(set(area5[i:i + 3] for i in range(0, len(area5), 3)))
bar5, gap5 = tuple(pixels(base5, 64, 128, fmt="R'G'B' u8")), tuple(pixels(base5, 71, 128, fmt="R'G'B' u8"))
print(f"    ぼかしたところの色の種類：{kinds}／棒 {bar5}／すきま {gap5}")
check(kinds > 1 and bar5 != gap5, "ぼかしたあとも1色にならず、棒とすきまの明るさの違いが残る")
img5.delete()

print("断る場面")
img4, base4 = make_screen()
layers_before = len(img4.get_layers())
st, _ = run_get(img4, kind="numbers")
check(st != OK, "パスがないときの番号は断った")
st, _ = run_get(img4, kind="frame")
check(st != OK, "選択範囲がないときの枠は断った")
make_path(img4, [[(10 + i * 6, 200) for i in range(100)]], "多すぎる点")
st, _ = run_get(img4, kind="numbers")
check(st != OK, "100 個の点は断った（番号は 99 まで）")
make_path(img4, [[(20, 200), (40, 200), (50, 200)]], "近い点")
st, _ = run_get(img4, kind="arrows", line_width=4)
check(st != OK, "最後の 2 点が矢印の先より近いときは断った")
make_path(img4, [[(100, 100)]], "隅")
st, _ = run_get(img4, kind="numbers", start=99)
check(st == OK, "最初の番号 99 で1つだけなら、置ける")
make_path(img4, [[(100, 100), (200, 100)]], "隅2")
st, _ = run_get(img4, kind="numbers", start=99)
check(st != OK, "99 の次（100）にかかるときは断った")
check(len(img4.get_layers()) == layers_before + 1 and len(group_of(img4)[0].get_children()) == 2,
      "断ったときは、レイヤーを足していない（足したのは 99 の1回分だけ）")
check(len(img4.get_selection().get_buffer().get(Gegl.Rectangle.new(0, 0, 1, 1), 1.0, "Y u8", Gegl.AbyssPolicy.NONE)) == 1
      and not Gimp.Selection.bounds(img4)[1], "選択範囲は、なしのまま")
check(not any(c.get_name().startswith("gpm-") for c in img4.get_channels())
      and not any(p.get_name().startswith("gpm-") for p in img4.get_paths()), "作業用のチャンネルとパスは残っていない")
img4.delete()

check(pixels(base, 0, 0, W, H) == before, "最後まで、画面のレイヤーの画素は変わっていない")
check(len(Gimp.get_images()) == n_images, "画像は増えていない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
