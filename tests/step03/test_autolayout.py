# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-38 オートレイアウト）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, shapes
PROC = "plug-in-gpm-autolayout"
OK = Gimp.PDBStatusType.SUCCESS
FONT = Gimp.Font.get_by_name("Sans-serif")


def run(image, layers, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(layers))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def canvas(w=480, h=240):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "地", 0, 0, w, h, "#ffffff")
    return img


def band(img, parent, cx, cy, w=120, h=40, raster=False):
    x0, y0 = cx - w // 2, cy - h // 2
    path = Gimp.Path.new(img, "帯")
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, shapes.flatten(shapes.rounded_rect((x0, y0, x0 + w, y0 + h), 50)), True)
    img.insert_path(path, None, 0)
    v = Gimp.VectorLayer.new(img, path)
    img.insert_layer(v, parent, 0)
    v.set_fill_color(Gegl.Color.new("#3050d0"))
    v.set_enable_fill(True)
    v.set_enable_stroke(False)
    v.refresh()
    if raster:
        v.rasterize()
    return v


def label(img, parent, text, cx, cy):
    t = Gimp.TextLayer.new(img, text, FONT, 20.0, Gimp.Unit.pixel())
    img.insert_layer(t, parent, 0)
    t.set_color(Gegl.Color.new("#ffffff"))
    t.set_offsets(cx - t.get_width() // 2, cy - t.get_height() // 2)
    return t


def button(img, name, text, cx, cy, w=120):
    g = Gimp.GroupLayer.new(img, name)
    img.insert_layer(g, None, 0)
    b = band(img, g, cx, cy, w)
    t = label(img, g, text, cx, cy)
    return g, b, t


def box(l):
    _, x, y = l.get_offsets()
    return (x, y, l.get_width(), l.get_height())


def ink(t):
    """文字のインクの横の範囲（画像の上の座標）。"""
    w, h = t.get_width(), t.get_height()
    a = bytes(t.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "A u8", Gegl.AbyssPolicy.NONE))
    xs = [x for x in range(w) if any(a[y * w + x] for y in range(h))]
    _, ox, oy = t.get_offsets()
    return ox + xs[0], ox + xs[-1] + 1


def outline(b):
    p = b.get_path()
    xs, ys = [], []
    for s in p.get_strokes():
        _, pts, _ = p.stroke_get_points(s)
        xs += pts[0::2]
        ys += pts[1::2]
    return (round(min(xs)), round(min(ys)), round(max(xs)) - round(min(xs)), round(max(ys)) - round(min(ys)))


def mid(bx):
    return bx[0] + bx[2] / 2


img = canvas()
gA, bA, tA = button(img, "自動：送信", "送信", 120, 60)
gB, bB, tB = button(img, "自動：詳しく見る", "詳しく見る", 360, 60)
gC, bC, tC = button(img, "自動：Download", "Download", 240, 170)
before = {n: outline(b) for n, b in (("A", bA), ("B", bB), ("C", bC))}

print("1回目：「自動」で始まるグループ 3 つ（帯はどれも 120×40）。既定の「見るだけ」")
st, lines = run(img, [], scope="named")
for t in lines:
    print("    " + t)
check(st == OK and "まだ動かしていません" in lines[0] and {n: outline(b) for n, b in (("A", bA), ("B", bB), ("C", bC))} == before,
      "見るだけのときは、帯も文字も動かしていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Image/GPM"], "開いている画像のレイヤーを動かすツールなので、メニューは「画像」")

print("2回目：動かす（基準は真ん中、余白 左右 24・上下 12、高さをそろえる）")
st, lines = run(img, [], scope="named", preview=False)
for t in lines:
    print("    " + t)
res = []
for n, b, t in (("A", bA, tA), ("B", bB, tB), ("C", bC, tC)):
    o, (i0, i1) = outline(b), ink(t)
    print(f"    {n}：帯 {o}、帯の真ん中 {mid(o):.0f}（前 {mid(before[n]):.0f}）、文字のインク {i0}〜{i1}、左の余白 {i0 - o[0]}・右の余白 {o[0] + o[2] - i1}")
    res.append(abs(mid(o) - mid(before[n])) <= 1 and abs((i0 - o[0]) - 24) <= 1 and abs((o[0] + o[2] - i1) - 24) <= 1)
check(st == OK and all(res), "3 つとも、帯の真ん中は動かさず、文字のインクの左右に 24 ずつの余白で帯を伸び縮みさせた")
check(len({outline(b)[3] for b in (bA, bB, bC)}) == 1 and all(b.is_vector_layer() and not b.is_rasterized() for b in (bA, bB, bC)),
      "高さは 3 つともそろい、帯はベクターレイヤーのまま")

print("3回目：文字を書きかえて、もう一度（A は「今すぐ送信する」、B は基準を左の端に）")
tA.set_text("今すぐ送信する")
oA = outline(bA)
st, lines = run(img, [tA], preview=False)
print("    " + lines[2])
nA = outline(bA)
oB = outline(bB)
tB.set_text("詳しく")
st2, lines = run(img, [gB], preview=False, anchor="left")
print("    " + lines[2])
nB = outline(bB)
print(f"    A：帯の幅 {oA[2]} → {nA[2]}、真ん中 {mid(oA):.0f} → {mid(nA):.0f}／B：左の端 {oB[0]} → {nB[0]}、幅 {oB[2]} → {nB[2]}")
check(st == OK and st2 == OK and nA[2] > oA[2] and abs(mid(nA) - mid(oA)) <= 1 and nB[0] == oB[0] and nB[2] < oB[2],
      "文字を長くすると帯が伸び（真ん中はそのまま）、左の端を基準にすると左の端は動かずに縮んだ")

print("4回目：高さをそろえない")
st, lines = run(img, [], scope="named", preview=False, same_height=False)
hs = {n: outline(b)[3] for n, b in (("A", bA), ("B", bB), ("C", bC))}
lh = {n: t.get_height() for n, t in (("A", tA), ("B", tB), ("C", tC))}
print(f"    帯の高さ：{hs}（文字レイヤーの高さ {lh} ＋ 上下の余白 12×2）")
check(st == OK and all(hs[n] == lh[n] + 24 for n in hs), "高さをそろえないと、帯の高さは、それぞれの文字レイヤーの高さ＋上下の余白になった")
run(img, [], scope="named", preview=False)

print("5回目：動かさない・断る場面")
g3 = Gimp.GroupLayer.new(img, "自動：3 つ入り")
img.insert_layer(g3, None, 0)
band(img, g3, 60, 215)
label(img, g3, "一", 60, 215)
gimp_io.add_rect_layer(img, g3, "飾り", 20, 200, 10, 10, "#ff0000")
gL, bL, tL = button(img, "自動：ロック", "ロック", 400, 215, w=100)
bL.set_lock_position(True)
gE, bE, tE = button(img, "自動：はみ出す", "とても長い文字を入れたボタン", 460, 120, w=60)
gR = Gimp.GroupLayer.new(img, "自動：普通のレイヤーの帯")
img.insert_layer(gR, None, 0)
band(img, gR, 240, 120, raster=True)
label(img, gR, "帯", 240, 120)
gS, bS, tS = button(img, "自動：空", " ", 300, 215, w=60)
st, lines = run(img, [], scope="named")
for t in lines:
    if t.startswith("「自動：3") or t.startswith("「自動：ロック") or t.startswith("「自動：はみ出す") or t.startswith("「自動：普通") or t.startswith("「自動：空"):
        print("    " + t)
c1 = st == OK and sum(1 for t in lines if "：" in t and ("動かしません" in t or "入れてください" in t or "空です" in t or "はみ出す" in t)) == 5
bg = img.get_layers()[-1]
st2, lines2 = run(img, [bg])
print(f"    グループの外のレイヤーを選んで： {lines2[0]}")
check(c1 and st2 != OK, "3 つ入り・ロック・はみ出す・普通のレイヤーの帯・空の文字の 5 つを動かさず理由を出し、グループがないときは断った")
img.delete()

print("失敗 1：普通のレイヤー（ラスタライズした角丸の帯）を、拡大・縮小で横に伸ばした")
q = canvas()
r = band(q, None, 120, 60, raster=True)


def corner(l):
    w, h = l.get_width(), l.get_height()
    a = bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "A u8", Gegl.AbyssPolicy.NONE))
    top = next(x for x in range(w) if a[x] > 127)
    left = next(y for y in range(h) if a[y * w] > 127)
    return top, left


c0 = corner(r)
r.scale(r.get_width() * 2, r.get_height(), True)
c1 = corner(r)
print(f"    角の丸み（上の辺で透明が続く幅・左の辺で透明が続く高さ）：{c0} → {c1}")
check(c1[0] > c0[0] * 1.5 and abs(c1[1] - c0[1]) <= 1, "角の丸みが横にだけ伸びて、だ円になった")

print("失敗 2：文字の枠を固定した文字レイヤーの幅で測った")
t2 = label(q, None, "送信", 120, 160)
t2.resize(300, 30)
i0, i1 = ink(t2)
print(f"    文字レイヤーの幅 {t2.get_width()} から帯 {t2.get_width() + 48}・文字のインクの幅 {i1 - i0} から帯 {i1 - i0 + 48}")
check(t2.get_width() + 48 > (i1 - i0 + 48) * 3, "枠の幅で測ると、短い「送信」に 348 の帯ができた")

print("失敗 3：左の端を動かさずに、右へだけ伸ばした（真ん中に置いたボタン）")
gq, bq, tq = button(q, "ボタン", "今すぐ送信する", 240, 120)
o = outline(bq)
i0, i1 = ink(tq)
w = (i1 - i0) + 48
print(f"    帯 {o[0]},{o[1]} から {o[2]} → 幅 {w}：真ん中 {mid(o):.0f} → {o[0] + w / 2:.0f}（画像の真ん中は 240）")
check(o[0] + w / 2 - mid(o) > 10, "真ん中に置いたボタンが、右へずれた")
q.delete()

print("記事の画像：上が整える前（帯はどれも 120）、下が整えたあと")
WORDS = (("OK", 90), ("詳しく見る", 260), ("今すぐ申しこむ", 430))
before_img = canvas(520, 100)
for t, cx in WORDS:
    button(before_img, f"自動：{t}", t, cx, 50)
after_img = canvas(520, 100)
for t, cx in WORDS:
    button(after_img, f"自動：{t}", t, cx, 50)
st, lines = run(after_img, [], scope="named", preview=False)
for t in lines:
    print("    " + t)
sheet = Gimp.Image.new(520, 210, Gimp.ImageBaseType.RGB)
bgl = Gimp.Layer.new(sheet, "地", 520, 210, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bgl, None, 0)
bgl.fill(Gimp.FillType.FOREGROUND)


def paste(src_img, y):
    dd = src_img.duplicate()
    dd.flatten()
    l = Gimp.Layer.new_from_drawable(dd.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(0, y)
    dd.delete()


paste(before_img, 0)
paste(after_img, 110)
sheet.flatten()
shots = OUT / "autolayout"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-autolayout.png", "png")
sheet.delete()
check(st == OK and lines[0].startswith("3 個") and (shots / "step03-autolayout.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-autolayout.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-autolayout.png")
print("GPM-TEST-OK")
