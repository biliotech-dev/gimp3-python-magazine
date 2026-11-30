# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-42 リピート柄）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, repeat
PROC = "plug-in-gpm-repeat"
OK = Gimp.PDBStatusType.SUCCESS
FMT = "R'G'B'A u8"


def run(image, **props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(image.get_selected_layers()))
    for k, v in props.items():
        cfg.set_property(k, v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None, None
    return r.index(0), list(r.index(1)), r.index(2), r.index(3)


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, FMT, Gegl.AbyssPolicy.NONE)), w, h


def flat(img):
    d = img.duplicate()
    l = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    l.resize_to_image_size()
    out = pixels(l)
    d.delete()
    return out


def at(px, x, y):
    b, w, _ = px
    return tuple(b[(y * w + x) * 4:(y * w + x) * 4 + 4])


def ellipse(img, layer, x, y, w, h, color):
    img.select_ellipse(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.Selection.none(img)


def motif(w=120, h=80):
    """地の色に、まん中の丸と、小さな丸。端にはかからない（ふつうに並べても継ぎ目は出ない）。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = gimp_io.add_rect_layer(img, None, "地", 0, 0, w, h, "#f4ead5")
    ellipse(img, l, w // 2 - 30, h // 2 - 30, 60, 60, "#c0392b")
    ellipse(img, l, 6, 6, 14, 14, "#1f3a5f")
    return img


def stripes(w=120, h=80):
    """横じま。左右の端が同じなので、ふつうの並びなら継ぎ目は出ない。"""
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "地", 0, 0, w, h, "#ffffff")
    for i, c in enumerate(("#1f3a5f", "#f2a900")):
        gimp_io.add_rect_layer(img, None, f"しま{i}", 0, 10 + 30 * i, w, 14, c)
    return img


def same_as_pattern(tile, unit, layout):
    """柄の単位のどの画素も、ずらして敷きつめた本当の柄と同じか。"""
    tb, w, h = tile
    ub, W, H = unit
    d = repeat.shift_of(layout, w, h)
    bad = 0
    for Y in range(H):
        for X in range(W):
            if layout == "half_drop":
                sx, sy = X % w, (Y - d * (X // w)) % h
            elif layout == "half_brick":
                sx, sy = (X - d * (Y // h)) % w, Y % h
            else:
                sx, sy = X, Y
            if ub[(Y * W + X) * 4:(Y * W + X) * 4 + 4] != tb[(sy * w + sx) * 4:(sy * w + sx) * 4 + 4]:
                bad += 1
    return bad


def state(img):
    return [(l.get_name(), l.get_width(), l.get_height(), hashlib.sha256(pixels(l)[0]).hexdigest()[:12]) for l in img.get_layers()]


m = motif()
tile = flat(m)
before = state(m)
made = []

print("1回目：ハーフドロップ（柄 120×80）")
st, lines, unit, chk = run(m, layout="half_drop")
for t in lines:
    print("    " + t)
u = flat(unit)
print(f"    柄の単位 {unit.get_width()}×{unit.get_height()}・3×3 の確かめ {chk.get_width()}×{chk.get_height()}")
print(f"    2 列目の上の端 (180,5)：{at(u, 180, 5)}・下の端 (180,75)：{at(u, 180, 75)}・まん中 (180,40)：{at(u, 180, 40)}")
check(st == OK and (unit.get_width(), unit.get_height()) == (240, 80) and (chk.get_width(), chk.get_height()) == (720, 240),
      "柄の単位は幅 2 倍の 240×80、確かめの画像は 3×3 の 720×240")
check(same_as_pattern(tile, u, "half_drop") == 0 and at(u, 180, 5) == at(u, 180, 75) == (0xc0, 0x39, 0x2b, 255),
      "2 列目は 40px 下にずれ、下にはみ出した丸の残りが上の端に回って、画素が全部ずらした柄と同じ")
check(all(b == 255 for b in u[0][3::4]) and all(b == 255 for b in flat(chk)[0][3::4]), "すき間（透明なところ）がない")
check(any("左右の継ぎ目" in t and "目立ちにくい" in t for t in lines) and any("上下の継ぎ目" in t and "目立ちにくい" in t for t in lines),
      "端に模様がかからない柄なので、継ぎ目は「目立ちにくい」")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "新しい画像を開くツールなので、メニューは「ファイル」")
made += [unit, chk]

print("2回目：ハーフブリックと、ふつうの並び")
st2, lines2, unit2, chk2 = run(m, layout="half_brick")
st3, lines3, unit3, chk3 = run(m, layout="grid")
print("    " + lines2[0])
print("    " + lines3[0])
check(st2 == OK and st3 == OK and (unit2.get_width(), unit2.get_height()) == (120, 160) and same_as_pattern(tile, flat(unit2), "half_brick") == 0
      and (unit3.get_width(), unit3.get_height()) == (120, 80) and same_as_pattern(tile, flat(unit3), "grid") == 0,
      "ハーフブリックは高さ 2 倍で 2 行目が 60px 右へずれ、ふつうの並びは柄と同じ")
made += [unit2, chk2, unit3, chk3]

print("3回目：高さが奇数（120×81）")
odd = motif(120, 81)
st, lines, unit4, chk4 = run(odd, layout="half_drop")
for t in lines[2:]:
    print("    " + t)
check(st == OK and "ずらす量 40px" in lines[0] and any("ちょうど半分ではありません" in t for t in lines)
      and same_as_pattern(flat(odd), flat(unit4), "half_drop") == 0, "81px は 40px ずらし、ちょうど半分ではないと書いた")
made += [unit4, chk4]

print("4回目：横じまの柄（失敗談3 の確かめ）")
s = stripes()
st5, lines5, u5, c5 = run(s, layout="grid")
st6, lines6, u6, c6 = run(s, layout="half_drop")
for t in lines5[2:4] + lines6[2:4]:
    print("    " + t)
check(st5 == OK and st6 == OK and "目立ちにくい" in lines5[2] and "継ぎ目が目立つおそれ" in lines6[2] and "40px 下" in lines6[2],
      "ふつうの並びでは目立たない左右の継ぎ目が、ハーフドロップでは「目立つおそれ」になった")
made += [u5, c5, u6, c6]

print("5回目：断る場面")
n0 = len(Gimp.get_images())
cases = []
hidden = motif()
for l in hidden.get_layers():
    l.set_visible(False)
wide, low = Gimp.Image.new(1001, 80, Gimp.ImageBaseType.RGB), Gimp.Image.new(120, 7, Gimp.ImageBaseType.RGB)
for what, img in (("幅 1001px", wide), ("高さ 7px", low), ("見えているレイヤーがない", hidden)):
    if not img.get_layers():
        gimp_io.add_rect_layer(img, None, "地", 0, 0, img.get_width(), img.get_height(), "#ffffff")
    st, lines, _, _ = run(img, layout="half_drop")
    print(f"    {what}： {lines[0]}")
    cases.append(st != OK)
    n0 += 1
check(all(cases) and len(Gimp.get_images()) == n0, "大きすぎる・小さすぎる・見えるレイヤーがない画像を断り、作りかけの画像を残さなかった")

print("6回目：もとの画像")
check(state(m) == before and len(m.get_layers()) == 1, "もとの画像のレイヤーと画素は変わっていない")

print("失敗 1：2 列目を半分下へずらしただけ（はみ出しを上に回さない）")
naive = Gimp.Image.new(240, 80, Gimp.ImageBaseType.RGB)
src = m.duplicate()
sl = src.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
for x, y in ((0, 0), (120, 40)):
    c = Gimp.Layer.new_from_drawable(sl, naive)
    naive.insert_layer(c, None, 0)
    c.set_offsets(x, y)
nl = naive.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
nl.resize_to_image_size()
npx = pixels(nl)
clear = sum(1 for a in npx[0][3::4] if a == 0)
print(f"    (180,5) の画素：{at(npx, 180, 5)}・透明な画素 {clear} 個（120×40 = {120 * 40}）")
check(clear == 120 * 40 and at(npx, 180, 5)[3] == 0, "2 列目の上に 120×40 の透明なすき間ができ、丸の下半分も切れた")

print("失敗 2：GIMP の「並べる」（plug-in-tile）で 2 倍に並べる")
tp = Gimp.get_pdb().lookup_procedure("plug-in-tile")
cfg = tp.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
cfg.set_property("image", src)
cfg.set_core_object_array("drawables", [sl])
cfg.set_property("new-width", 240)
cfg.set_property("new-height", 160)
cfg.set_property("new-image", True)
r = tp.run(cfg)
timg = r.index(1)
tpx = flat(timg)
print(f"    引数：{[a.get_name() for a in tp.get_arguments()]}")
print(f"    できた画像 {timg.get_width()}×{timg.get_height()}・(60,40)：{at(tpx, 60, 40)}・(180,40)：{at(tpx, 180, 40)}・(180,0)：{at(tpx, 180, 0)}")
check(r.index(0) == OK and at(tpx, 180, 40) == at(tpx, 60, 40) and at(tpx, 180, 0) == at(tpx, 60, 0)
      and same_as_pattern(tile, tpx, "half_drop") > 0,
      "ずらす引数がなく、2 列目も 1 列目と同じ高さに並んだ（ふつうの並びしか作れない）")
timg.delete()
src.delete()
naive.delete()

print("失敗 3：横じまの柄を、ふつうの並びで確かめただけで「継ぎ目なし」とした")
sp = flat(u6)
print(f"    ハーフドロップの単位の 119→120 列目（y=12）：{at(sp, 119, 12)} → {at(sp, 120, 12)}")
check(at(sp, 119, 12) != at(sp, 120, 12) and "目立ちにくい" in lines5[2], "ふつうの並びでは合格でも、ハーフドロップではしまが段になって切れた")

print("記事の画像：左が柄、右がハーフドロップを 3×3 に並べた確かめの画像（GIMP で並べたもの）")
sheet = Gimp.Image.new(900, 270, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(sheet, None, "地", 0, 0, 900, 270, "#ffffff")
for img, x, y in ((m, 15, 95), (chk, 165, 15)):
    d = img.duplicate()
    d.flatten()
    lay = Gimp.Layer.new_from_drawable(d.get_layers()[0], sheet)
    sheet.insert_layer(lay, None, 0)
    lay.set_offsets(x, y)
    d.delete()
for x, y, w, h in ((14, 94, 122, 82), (164, 14, 242, 82)):      # 柄と、柄の単位 1 つ分の枠
    for r_ in ((x, y, w, 1), (x, y + h - 1, w, 1), (x, y, 1, h), (x + w - 1, y, 1, h)):
        gimp_io.add_rect_layer(sheet, None, "枠", *r_, "#333333")
sheet.flatten()
shots = OUT / "repeat_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-repeat.png", "png")
sheet.delete()
check((shots / "step03-repeat.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-repeat.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-repeat.png")
for img in made + [m, odd, s, hidden, wide, low]:
    img.delete()
print("GPM-TEST-OK")
