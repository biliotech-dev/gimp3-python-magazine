# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-44 漫画のコマ割り）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, komawari
PROC = "plug-in-gpm-komawari"
OK = Gimp.PDBStatusType.SUCCESS


def run(**props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k, v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), None, [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def pick_font(names):
    for n in names:
        f = Gimp.Font.get_by_name(n)
        if f is not None:
            return f
    return Gimp.Font.get_by_name("Sans-serif")


def alpha_row(layer, y):
    w = layer.get_width()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, y, w, 1), 1.0, "A u8", Gegl.AbyssPolicy.NONE))


def alpha_col(layer, x):
    h = layer.get_height()
    return bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, 0, 1, h), 1.0, "A u8", Gegl.AbyssPolicy.NONE))


def runs(a):
    """不透明（128 以上）の続きを [(始まり, 終わり)] で。"""
    out, s = [], None
    for i, v in enumerate(a):
        if v >= 128 and s is None:
            s = i
        if v < 128 and s is not None:
            out.append((s, i))
            s = None
    if s is not None:
        out.append((s, len(a)))
    return out


def gaps_of(rs):
    return [b[0] - a[1] for a, b in zip(rs, rs[1:])]


def bounds(img, ch):
    img.select_item(Gimp.ChannelOps.REPLACE, ch)
    _, _, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    Gimp.Selection.none(img)
    return x1, y1, x2, y2


def mm(px, dpi):
    return komawari.mm_of(px, dpi)


other = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(other, None, "開いていた画像", 0, 0, 64, 64, "#336699")
n_images = len(Gimp.get_images())

print("1回目：B5・600dpi・段ごとのコマの数 1,2,2（最初の値）")
st, img, lines = run()
for t in lines:
    print("    " + t)
_, xr, yr = img.get_resolution()
chs = img.get_channels()
print(f"    画像 {img.get_width()}×{img.get_height()}px・解像度 {xr:g}dpi・レイヤー {[l.get_name() for l in img.get_layers()]}")
print(f"    チャンネル：{[c.get_name() for c in chs]}")
guides, gd = [], img.find_next_guide(0)
while gd:
    guides.append((img.get_guide_orientation(gd), img.get_guide_position(gd)))
    gd = img.find_next_guide(gd)
print(f"    ガイド {len(guides)} 本（縦 {sorted(p for o, p in guides if o == Gimp.OrientationType.VERTICAL)}）")
check(st == OK and (img.get_width(), img.get_height()) == (4441, 6213) and xr == 600 and yr == 600
      and [l.get_name() for l in img.get_layers()] == ["枠線", "用紙"] and len(guides) == 8,
      "(182+3×2)×(257+3×2)mm を 600dpi で 4441×6213px にし、解像度を記録し、仕上がりと基本枠にガイドを 8 本引いた")
b2, b3 = bounds(img, chs[1]), bounds(img, chs[2])
print(f"    コマ 2 の左端 x={b2[0]}・コマ 3 の左端 x={b3[0]}（同じ 2 段目）")
check([c.get_name() for c in chs] == ["コマ 1（1 段目）", "コマ 2（2 段目）", "コマ 3（2 段目）", "コマ 4（3 段目）", "コマ 5（3 段目）"]
      and b2[0] > b3[0], "コマ 1〜5 をチャンネルにし、同じ段では右のコマを先の番号にした（右から左）")
fr = img.get_layers()[0]
pl = komawari.plan("b5", 600, "1,2,2")
mid = pl.panels[1].y + pl.panels[1].h // 2
row = runs(alpha_row(fr, mid))
col = runs(alpha_col(fr, pl.panels[1].x + pl.panels[1].w // 2))
gx, gy = gaps_of(row)[1], [g for g in gaps_of(col) if g < 400]
print(f"    2 段目の真ん中の横 1 行：枠線 {row}・コマとコマの白いすき間 {gx}px（{mm(gx, 600):.2f}mm）")
print(f"    右のコマの縦 1 列：段と段の白いすき間 {gy}px（{', '.join(f'{mm(g, 600):.2f}' for g in gy)}mm）")
check(abs(mm(gx, 600) - 5.0) < 0.05 and all(abs(mm(g, 600) - 9.0) < 0.05 for g in gy) and len(gy) == 2,
      "画素で数えても、左右のすき間は 5mm、段のすき間は 9mm のまま（枠線をコマの内側に引いたから）")
p1 = pl.panels[1]
edge = alpha_row(fr, mid)
print(f"    右のコマの右の辺：x={p1.x + p1.w - 1} の不透明度 {edge[p1.x + p1.w - 1]}・すぐ外の x={p1.x + p1.w} は {edge[p1.x + p1.w]}・基本枠の右の端 x={pl.inner.x + pl.inner.w}")
check(edge[p1.x + p1.w - 1] == 255 and edge[p1.x + p1.w] == 0 and p1.x + p1.w == pl.inner.x + pl.inner.w,
      "枠線は基本枠からはみ出していない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}・開いていた画像のレイヤー {[l.get_name() for l in other.get_layers()]}")
check(menu == ["<Image>/File/GPM"] and [l.get_name() for l in other.get_layers()] == ["開いていた画像"]
      and len(Gimp.get_images()) == n_images + 1, "新しい画像を作るツールなので、メニューは「ファイル」。開いていた画像は変えていない")
img.delete()

print("2回目：B4・300dpi、段の高さの比 2,1,1、左から右（横書きの本）")
st, i2, l2 = run(paper="b4", dpi=300, rows="1,3,3", heights="2,1,1", direction="ltr")
for t in l2:
    print("    " + t)
c2 = i2.get_channels()
t2 = komawari.plan("b4", 300, "1,3,3", "2,1,1", rtl=False).line
bb = [bounds(i2, c) for c in c2]
print(f"    コマ 2 の左端 x={bb[1][0]}・コマ 4 の左端 x={bb[3][0]}・1 段目の高さ {bb[0][3] - bb[0][1]}px・2 段目 {bb[1][3] - bb[1][1]}px")
check(st == OK and bb[1][0] < bb[3][0] and abs((bb[0][3] - bb[0][1] + 2 * t2) / (bb[1][3] - bb[1][1] + 2 * t2) - 2) < 0.02
      and "左上" in l2[0] and i2.get_width() == round(263 * 300 / 25.4),
      "左から右では、コマ 2 が左。1 段目は 2 段目の約 2 倍の高さ。B4 の基本枠 180×270mm で作った")
check(any("300dpi" in t and "600dpi" in t for t in l2) and any("このツールの目安" in t for t in l2),
      "300dpi なので、白黒の漫画原稿は 600dpi 以上が多いと書き、仕上がり B4 の本の基本枠は目安だと書いた")
i2.delete()
st, i3, l3 = run(dpi=600, rows="3,3,3", side_gap_mm=9.0, tier_gap_mm=5.0)
for t in l3[3:]:
    print("    " + t)
check(st == OK and any("9 コマ" in t for t in l3) and any("左右の間隔が段の間隔より広い" in t for t in l3),
      "9 コマ・左右の間隔が段より広いときは、読みにくくなる注意を出した")
i3.delete()

print("3回目：断る場面")
before = len(Gimp.get_images())
refused = []
for what, kw in (("5 コマの段", dict(rows="5")), ("記号のまじった数", dict(rows="2;rm -rf ~")), ("空きのある区切り", dict(rows="1,,2")),
                 ("16 コマ", dict(rows="4,4,4,4")), ("高さの比の数が合わない", dict(rows="1,2,2", heights="2,1"))):
    st, _x, lr = run(**kw)
    print(f"    {what}： {lr[0]}")
    refused.append(st != OK)
check(all(refused) and len(Gimp.get_images()) == before, "5 つとも断り、画像を作らなかった")

print("4回目：投稿用（B4 の原稿用紙・仕上がり 220×310mm）・300dpi、全角で書いた「１，２，２」")
st, i7, l7 = run(paper="toukou", dpi=300, rows="１，２，２")
for t in l7:
    print("    " + t)
gs, g = [], i7.find_next_guide(0)
while g:
    gs.append((i7.get_guide_orientation(g), i7.get_guide_position(g)))
    g = i7.find_next_guide(g)
vs = sorted(p for o, p in gs if o == Gimp.OrientationType.VERTICAL)
hs = sorted(p for o, p in gs if o == Gimp.OrientationType.HORIZONTAL)
w3 = [round(mm(vs[5 - k] - vs[k], 300), 1) for k in range(3)]
h3 = [round(mm(hs[5 - k] - hs[k], 300), 1) for k in range(3)]
print(f"    画像 {i7.get_width()}×{i7.get_height()}px（{mm(i7.get_width(), 300):.1f}×{mm(i7.get_height(), 300):.1f}mm）・ガイド {len(gs)} 本")
print(f"    ガイドの間の幅（外から）：{w3}mm・高さ：{h3}mm・チャンネル {len(i7.get_channels())} 本")
check(st == OK and (i7.get_width(), i7.get_height()) == (3035, 4299) and len(gs) == 12
      and all(abs(a - b) <= 0.15 for a, b in zip(w3 + h3, [240, 220, 180, 330, 310, 270]))   # 丸めのずれは 1px（0.08mm）まで
      and len(i7.get_channels()) == 5,
      "B4 の紙（257×364mm）に、塗り足し 240×330mm・仕上がり 220×310mm・基本枠 180×270mm のガイドを真ん中に引き、全角の数も読んだ")
i7.delete()

print("失敗 1：左から右の順で番号をつけた（横書きの本のつもりのまま）")
st, i4, _l = run(direction="ltr")
c4 = i4.get_channels()
x2, x3 = bounds(i4, c4[1])[0], bounds(i4, c4[2])[0]
print(f"    2 段目：「{c4[1].get_name()}」の左端 x={x2}・「{c4[2].get_name()}」の左端 x={x3}")
check(x2 < x3, "コマ 2 が左になった。右から読む漫画では、コマ 3 のほうを先に読まれる")
i4.delete()

print("失敗 2：コマの四角を選択範囲にして、「選択範囲の境界線を描画」で枠を引いた")
i5 = Gimp.Image.new(pl.width, pl.height, Gimp.ImageBaseType.RGB)
i5.set_resolution(600, 600)
l5 = Gimp.Layer.new(i5, "枠線", pl.width, pl.height, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
i5.insert_layer(l5, None, 0)
l5.fill(Gimp.FillType.TRANSPARENT)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#000000"))
Gimp.context_set_line_width(pl.line)
Gimp.context_set_line_width_unit(Gimp.Unit.pixel())
for p in pl.panels:
    i5.select_rectangle(Gimp.ChannelOps.REPLACE, p.x, p.y, p.w, p.h)
    l5.edit_stroke_selection()
Gimp.context_pop()
Gimp.Selection.none(i5)
r5 = runs(alpha_row(l5, mid))
g5 = gaps_of(r5)[1]
print(f"    線の太さ {pl.line}px・2 段目の横 1 行：枠線 {r5}・白いすき間 {g5}px（{mm(g5, 600):.2f}mm）")
print(f"    右の枠線の外の端 x={r5[-1][1]}（基本枠の右の端 x={pl.inner.x + pl.inner.w}）")
check(g5 <= gx - pl.line + 2 and r5[-1][1] > pl.inner.x + pl.inner.w,
      "線は境界の真ん中に引かれるので、すき間が線の太さの分だけせまくなり、枠線が基本枠からはみ出した")
i5.delete()

print("失敗 3：画素の数だけ 600dpi に合わせて、画像の解像度を記録しなかった")
i6 = Gimp.Image.new(pl.width, pl.height, Gimp.ImageBaseType.RGB)
_, rx, _ry = i6.get_resolution()
print(f"    {pl.width}×{pl.height}px・記録された解像度 {rx:g}dpi → 印刷の大きさ {mm(pl.width, rx):.0f}×{mm(pl.height, rx):.0f}mm")
check(rx != 600 and mm(pl.width, rx) > 300, "解像度を記録しないと、B5（182×257mm）の原稿が、ずっと大きな紙の大きさになった")
i6.delete()

print("記事の画像：B5・300dpi・1,2,2 の原稿（番号と、仕上がり・基本枠の線は、画像のために足したもの）")
st, im, _l = run(dpi=300)
p3 = komawari.plan("b5", 300, "1,2,2")
font = pick_font(["Noto Sans CJK JP Bold", "Noto Sans CJK JP Regular", "Noto Sans CJK JP"])
for r, color in ((p3.trim, "#e05050"), (p3.inner, "#3a8ee6")):
    for x, y, w, h in ((r.x, r.y, r.w, 3), (r.x, r.y + r.h - 3, r.w, 3), (r.x, r.y, 3, r.h), (r.x + r.w - 3, r.y, 3, r.h)):
        gimp_io.add_rect_layer(im, None, "線", x, y, w, h, color)
for p in p3.panels:
    t = Gimp.TextLayer.new(im, str(p.number), font, 160, Gimp.Unit.pixel())
    im.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#9a9a9a"))
    t.set_offsets(p.x + (p.w - t.get_width()) // 2, p.y + (p.h - t.get_height()) // 2)
im.flatten()
im.scale(im.get_width() * 700 // im.get_height(), 700)
shots = OUT / "komawari_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(im, shots / "step03-komawari.png", "png")
im.delete()
check((shots / "step03-komawari.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-komawari.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-komawari.png")
other.delete()
print("GPM-TEST-OK")
