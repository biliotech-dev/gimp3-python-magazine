# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-23 シェイプ）。AI ではない手元の計算だけ
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Babl
from gpm_core import gimp_io, shapes
PROC = "plug-in-gpm-shapes"
OK = Gimp.PDBStatusType.SUCCESS
if not hasattr(Gimp, "VectorLayer"):
    skip("この GIMP にはベクターレイヤーがありません（3.2 から）")


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def scene(w=600, h=400):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    bg.fill(Gimp.FillType.WHITE)
    return img, bg


def pixels(layer):
    w, h = layer.get_width(), layer.get_height()
    px = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    return w, h, px


def at(layer, x, y):
    w, h, px = pixels(layer)
    ox, oy = layer.get_offsets()[1:]
    i = ((y - oy) * w + (x - ox)) * 4
    return tuple(px[i:i + 4])


def top_row(layer, x):
    w, h, px = pixels(layer)
    ox, oy = layer.get_offsets()[1:]
    for y in range(h):
        if px[(y * w + x - ox) * 4 + 3] > 128:
            return y + oy
    return None


def opaque_box(layer):
    w, h, px = pixels(layer)
    ox, oy = layer.get_offsets()[1:]
    xs = [i % w for i in range(w * h) if px[i * 4 + 3] > 128]
    ys = [i // w for i in range(w * h) if px[i * 4 + 3] > 128]
    return (min(xs) + ox, min(ys) + oy, max(xs) + ox + 1, max(ys) + oy + 1)


def vec(img, trips, fill, name):
    """このツールと同じ手順で、点の並びからベクターレイヤーを作る（比べる図の「まちがった作り方」の側に使う）。"""
    path = Gimp.Path.new(img, name)
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, shapes.flatten(trips), True)
    img.insert_path(path, None, 0)
    layer = Gimp.VectorLayer.new(img, path)
    layer.set_name(name)
    img.insert_layer(layer, None, 0)
    layer.set_fill_color(Gegl.Color.new(fill))
    layer.set_enable_fill(True)
    layer.set_enable_stroke(False)
    layer.refresh()
    return layer


def caption(img, s, x, y, size=18.0):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name("Sans-serif"), size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#333333"))
    t.set_offsets(x, y)
    return t


def guide(img, bg, rects, color="#9e9e9e"):
    """細い線（1 画素の四角を塗って）を引く。目安の線用。"""
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    for (x, y, w, h) in rects:
        img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
        bg.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.Selection.none(img)
    Gimp.context_pop()


def save_shot(img, name):
    shots = OUT / "shapes_photo"
    shots.mkdir(exist_ok=True)
    d = img.duplicate()
    gimp_io.export_image(d, shots / name, "png")
    d.delete()
    if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
        shutil.copy2(shots / name, Path(os.environ["GPM_SAVE_IMAGES"]) / name)
    return shots / name


def sel(img):
    _ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    return "なし" if not nonempty else f"({x1}, {y1})-({x2}, {y2})"


print("600×400 の白い画像と、選択範囲 (100, 50)-(300, 250)")
print("1回目：星（先 5 つ・へこみ 38%）")
IMG, bg = scene()
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 100, 50, 200, 200)
st, lines = run(IMG, [bg])
for t in lines:
    print("   ", t)
layers = IMG.get_layers()
star = layers[0]
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in layers)}")
check(st == OK and isinstance(star, Gimp.VectorLayer) and layers[1] == bg, "背景のすぐ上に、ベクターレイヤーを足した")
box = opaque_box(star)
print(f"    塗ったところ：({box[0]}, {box[1]})-({box[2]}, {box[3]})・真ん中の上の端 y={top_row(star, 200)}")
check(abs(box[1] - 50) <= 3 and top_row(star, 200) == box[1], "星の先が真上（x=200）を向いた（とがった先は、うすい画素の分 2〜3 画素下がる）")
check(at(star, 200, 150)[:3] == (0xe8, 0xa3, 0x3d), "真ん中を塗りの色（#e8a33d）で塗った")
check(not star.get_enable_stroke() and box[2] - box[0] <= 192, "線はつけていない（形のぶんの大きさだけ）")
paths = [p.get_name() for p in IMG.get_paths()]
print(f"    パス：{paths}")
check(star.get_path() is not None and paths == ["GPM 星"], "形はパスとして残っている（あとから直せる）")
check(sel(IMG) == "(100, 50)-(300, 250)", "選択範囲は変えていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：角丸長方形（丸み 25%・線 4px）・六角形・上向きの矢印")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 350, 50, 200, 120)
st, lines = run(IMG, [bg], shape="rounded", radius=25, stroke_width=4, fill_color="#2e86c1")
for t in lines:
    print("   ", t)
rr = IMG.get_layers()[-2]
check(st == OK and rr.get_name().startswith("角丸長方形") and rr.get_enable_stroke() and rr.get_stroke_width() == 4.0,
      "角丸長方形に、4px の線をつけた")
print(f"    角 (350, 50) の色：{at(rr, 352, 52)}・辺の真ん中 (450, 51) の色：{at(rr, 450, 51)[:3]}")
check(at(rr, 352, 52)[3] < 128 and at(rr, 450, 51)[3] > 200, "角は丸く欠けていて、辺には線がある")
Gimp.Selection.none(IMG)
st, lines = run(IMG, [bg], shape="polygon", points=6)
print("   ", lines[0])
check(st == OK and "多角形・角 6 つ" in lines[0] and "画像の真ん中" in lines[0], "選択範囲がないときは、画像の真ん中に六角形")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 400, 220, 120, 160)
st, lines = run(IMG, [bg], shape="arrow", direction="up", fill_color="#c0392b")
print("   ", lines[0])
ar = IMG.get_layers()[-2]                     # いちばん新しいのは、背景のすぐ上
print(f"    矢印の上の端：x=460 で y={top_row(ar, 460)}・x=410 で y={top_row(ar, 410)}")
check(st == OK and abs(top_row(ar, 460) - 220) <= 3 and top_row(ar, 410) > 260, "矢印の先が上を向いた")
IMG.delete()

print("3回目：断る場面")
IMG, bg = scene()
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 100, 50, 200, 200)
n0 = len(IMG.get_layers())
for label, props in (("色に red と書いた", {"fill_color": "red"}), ("色に #12345 と書いた", {"fill_color": "#12345"}),
                     ("線の色に命令の文字を書いた", {"stroke_width": 2, "stroke_color": "#fff;rm"})):
    st, lines = run(IMG, [bg], **props)
    print(f"    {label}： {lines[0]}")
    check(st != OK, f"{label}ときは断った")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 3, 3)
st, lines = run(IMG, [bg])
print("    3×3 の選択範囲：", lines[0])
check(st != OK, "小さすぎる四角は断った")
check(len(IMG.get_layers()) == n0 and len(IMG.get_paths()) == 0, "断ったときは、レイヤーもパスも足していない")
cfg = Gimp.get_pdb().lookup_procedure(PROC).create_config()
cfg.set_property("points", 2)
print(f"    角の数の欄に 2 を入れて読み返すと：{cfg.get_property('points')}")
check(cfg.get_property("points") == 5, "角の数 2 は、設定の欄に入らなかった（このツールの 3〜100 の確かめは単体テスト）")
IMG.delete()

print("失敗 1：最初の頂点を 0°（右）に置いた")
b = (100.0, 50.0, 300.0, 250.0)
for deg in (0.0, -90.0):
    t = shapes.star(b, 5, 38, start_deg=deg)
    tp = shapes.top_point(t)
    print(f"    最初の頂点 {deg:g}°：いちばん上の点 ({tp[0]:.1f}, {tp[1]:.1f})")
check(abs(shapes.top_point(shapes.star(b, 5, 38, start_deg=-90.0))[0] - 200) < 0.01, "-90° から始めると、先が真上の真ん中に来る")
print("    比べる図：左は 0° から作った星（このツールと同じ手順で）、右はこのツールの星。灰色の線は、四角の上の端と真ん中")
IMG, bg = scene(600, 320)
guide(IMG, bg, [(40, 60, 220, 1), (340, 60, 220, 1), (150, 50, 1, 230), (450, 50, 1, 230)])
left = vec(IMG, shapes.star((50.0, 60.0, 250.0, 260.0), 5, 38, start_deg=0.0), "#e8a33d", "0° から")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 350, 60, 200, 200)
st, lines = run(IMG, [bg])
right = IMG.get_layers()[-2]
Gimp.Selection.none(IMG)
caption(IMG, "0° から（傾く）", 85, 275)
caption(IMG, "-90° から（このツール）", 360, 275)
print(f"    左の星のいちばん上 y={opaque_box(left)[1]}・右の星のいちばん上 y={opaque_box(right)[1]}（四角の上の端は y=60）")
f = save_shot(IMG, "step03-shapes-start.png")
check(st == OK and opaque_box(left)[1] > opaque_box(right)[1] + 3 and f.exists(),
      "0° と -90° の星を並べた図を書き出した（左は上の端にとどかない）")
IMG.delete()

print("失敗 2：角の丸みのハンドルを、半径と同じ長さにした")
for name, k in (("半径と同じ（1.0）", 1.0), ("半径の半分（0.5）", 0.5), ("KAPPA（0.5523）", shapes.KAPPA)):
    print(f"    半径 50px・ハンドル {name}：円からのずれ {shapes.arc_error(50, k):.2f}px")
check(shapes.arc_error(50, shapes.KAPPA) < 0.05 < 1 < shapes.arc_error(50, 1.0), "KAPPA だと、円からのずれが 0.05px より小さい")
print("    比べる図：200×200 の四角に丸み 50%（円になるはず）。左はハンドル 1.0、右はこのツール（KAPPA）。赤い線は本当の円")
IMG, bg = scene(600, 320)
left = vec(IMG, shapes.rounded_rect((50.0, 50.0, 250.0, 250.0), 50, kappa=1.0), "#2e86c1", "ハンドル 1.0")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 350, 50, 200, 200)
st, lines = run(IMG, [bg], shape="rounded", radius=50, fill_color="#2e86c1")
right = IMG.get_layers()[-2]
ring = Gimp.Layer.new(IMG, "本当の円", 600, 320, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
IMG.insert_layer(ring, None, 0)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#e74c3c"))
Gimp.context_set_line_width_unit(Gimp.Unit.pixel())
Gimp.context_set_line_width(2.0)
Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
for x0 in (50, 350):
    IMG.select_ellipse(Gimp.ChannelOps.REPLACE, x0, 50, 200, 200)
    ring.edit_stroke_selection()
Gimp.context_pop()
Gimp.Selection.none(IMG)
caption(IMG, "ハンドル 1.0（ふくらむ）", 55, 275)
caption(IMG, "KAPPA 0.5523（このツール）", 345, 275)
lb, rb = at(left, 228, 228), at(right, 528, 228)
print(f"    斜め 45° の円の少し外 (228, 228)：左 {'塗りあり' if lb[3] > 128 else '塗りなし'}・右 (528, 228)：{'塗りあり' if rb[3] > 128 else '塗りなし'}")
f = save_shot(IMG, "step03-shapes-kappa.png")
check(st == OK and lb[3] > 128 and rb[3] < 128 and f.exists(),
      "ハンドル 1.0 と KAPPA を並べた図を書き出した（1.0 は円の外まで塗る）")
IMG.delete()

print("失敗 3：ベクターレイヤーを、作ったまま使った")
IMG, bg = scene()
p = Gimp.Path.new(IMG, "四角")
p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, shapes.flatten(shapes.rounded_rect((50, 50, 200, 150), 0)), True)
IMG.insert_path(p, None, 0)
raw = Gimp.VectorLayer.new(IMG, p)
IMG.insert_layer(raw, None, 0)
raw.refresh()
print(f"    そのまま：線 {raw.get_enable_stroke()}・太さ {raw.get_stroke_width():g}px・大きさ {raw.get_width()}×{raw.get_height()}・"
      f"辺 (125, 50) の色 {at(raw, 125, 50)[:3]}")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 250, 50, 150, 100)
st, lines = run(IMG, [bg], shape="rounded", radius=0)
mine = IMG.get_layers()[-2]
print(f"    このツール：線 {mine.get_enable_stroke()}・大きさ {mine.get_width()}×{mine.get_height()}")
check(raw.get_enable_stroke() and (raw.get_width(), raw.get_height()) != (150, 100) and not mine.get_enable_stroke(),
      "そのままだと線がついて大きさが変わる。このツールは線を切る")
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#0000ff"))
Gimp.context_set_background(Gegl.Color.new("#00ff00"))
blue = Gimp.VectorLayer.new(IMG, p)
IMG.insert_layer(blue, None, 0)
blue.refresh()
Gimp.context_pop()
print(f"    描画色を青・背景色を緑にしてから：線 {blue.get_enable_stroke()}・太さ {blue.get_stroke_width():g}px・"
      f"辺 (125, 50) の色 {at(blue, 125, 50)[:3]}・真ん中 (125, 100) の色 {at(blue, 125, 100)[:3]}")
check(at(blue, 125, 50)[:3] == (0, 0, 255) and at(blue, 125, 100)[:3] == (0, 255, 0),
      "線の色は描画色、塗りの色は背景色から来る（黒と決まっているわけではない）")
IMG.delete()

print("記事の画像：800×300 の紙に、角丸長方形・星・六角形・矢印を並べた")
sc, paper = scene(800, 300)
paper.fill(Gimp.FillType.WHITE)
for (x, y, w, h), props in (((30, 90, 170, 120), {"shape": "rounded", "radius": 30, "fill_color": "#2e86c1"}),
                            ((225, 60, 180, 180), {"shape": "star", "fill_color": "#e8a33d"}),
                            ((430, 70, 160, 160), {"shape": "polygon", "points": 6, "fill_color": "#27ae60", "stroke_width": 6}),
                            ((615, 100, 160, 100), {"shape": "arrow", "direction": "right", "fill_color": "#c0392b"})):
    sc.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    st, lines = run(sc, [paper], **props)
    print("   ", lines[0])
Gimp.Selection.none(sc)
shots = OUT / "shapes_photo"
shots.mkdir(exist_ok=True)
d = sc.duplicate()
gimp_io.export_image(d, shots / "step03-shapes.png", "png")
d.delete()
check(st == OK and (shots / "step03-shapes.png").exists(), "4 つの形を並べた画像を書き出した（800×300、このツールの本当の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-shapes.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-shapes.png")
sc.delete()
print("GPM-TEST-OK")
