# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-21 ワープテキスト）。AI ではない手元の計算だけ
import math, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io, warptext
PROC = "plug-in-gpm-warptext"
OK = Gimp.PDBStatusType.SUCCESS
BOLD = Gimp.Font.get_by_name("Sans-serif Bold")
if BOLD is None:
    skip("フォント Sans-serif Bold がありません")


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", drawables)
    try:
        for k, v in props.items():
            cfg.set_property(k.replace("_", "-"), v)
    except TypeError as e:
        return None, [f"GIMP が引数を受けつけませんでした（{str(e)[:60]}）"]
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def scene():
    img = Gimp.Image.new(800, 400, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", 800, 400, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    t = Gimp.TextLayer.new(img, "HELLO GIMP", BOLD, 80.0, Gimp.Unit.pixel())
    t.set_name("文字")
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#1f4e8c"))
    t.set_offsets(120, 150)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 50, 50)
    return img, bg, t


def alpha_cols(layer):
    w, h = layer.get_width(), layer.get_height()
    px = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    return w, h, px


def top_row(layer, x_img):
    w, h, px = alpha_cols(layer)
    ox, oy = layer.get_offsets()[1:]
    x = x_img - ox
    for y in range(h):
        if px[(y * w + x) * 4 + 3] > 128:
            return y + oy
    return None


def sel():
    _ok, empty, x1, y1, x2, y2 = Gimp.Selection.bounds(IMG)
    return "なし" if not empty else f"({x1}, {y1})-({x2}, {y2})"


print("800×400 の画像：文字レイヤー「HELLO GIMP」（Sans-serif Bold・80px・#1f4e8c）と、選択範囲 (10, 10)-(60, 60)")
print("1回目：アーチ・強さ 50")
IMG, bg, txt = scene()
before_text = (txt.get_text(), txt.get_font_size()[0], txt.get_offsets()[1:])
st, lines = run(IMG, [txt], style="arch", bend=50)
for t in lines:
    print("   ", t)
layers = IMG.get_layers()
out = layers[0]
print(f"    レイヤー（上から）：{'・'.join(l.get_name() for l in layers)}")
check(st == OK and out.get_name() == "文字（アーチ）" and layers[1] == txt, "文字レイヤーのすぐ上に、新しいレイヤーを足した")
check(not txt.get_visible() and (txt.get_text(), txt.get_font_size()[0], txt.get_offsets()[1:]) == before_text,
      "元の文字レイヤーは、目のマークを外しただけ（文字・大きさ・位置はそのまま）")
cx = txt.get_offsets()[1] + txt.get_width() // 2
lx = txt.get_offsets()[1] + 12
print(f"    いちばん上の塗り：左の H の上 y={top_row(out, lx)}・真ん中の上 y={top_row(out, cx)}")
check(top_row(out, cx) < top_row(out, lx) - 15, "真ん中が持ち上がった")
w, h, px = alpha_cols(out)
solid = [tuple(px[i:i + 3]) for i in range(0, len(px), 4) if px[i + 3] == 255]
print(f"    塗った色：{solid[len(solid) // 2]}・不透明の画素 {len(solid):,}")
check(solid and all(abs(a - b) <= 1 for a, b in zip(solid[len(solid) // 2], (31, 78, 140))), "文字の色（#1f4e8c）で塗った")
print(f"    選択範囲：{sel()}・パスの数：{len(IMG.get_paths())}")
check(sel() == "(10, 10)-(60, 60)", "使っていた選択範囲は、元に戻した")
check(len(IMG.get_paths()) == 0, "作業用のパスは消した")
paths = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{paths}")
check(paths == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：円弧・強さ 100（半円）、元の文字レイヤーは見せたまま")
txt.set_visible(True)
st, lines = run(IMG, [txt], style="arc", bend=100, hide_original=False)
for t in lines:
    print("   ", t)
arc = IMG.get_layers()[1]
check(st == OK and arc.get_name() == "文字（円弧）" and txt.get_visible(), "円弧のレイヤーを足し、元の文字は見せたまま")
check(arc.get_height() > arc.get_width() * 0.4, "半円なので、高さが幅の 4 割より大きい")
for style in ("flag", "bulge"):
    st, lines = run(IMG, [txt], style=style, bend=-40)
    print("   ", lines[0])
    check(st == OK, f"{warptext.LABELS[style]}（強さ -40）もかけられた")

print("3回目：断る場面")
n = len(IMG.get_layers())
st, lines = run(IMG, [bg], style="arch", bend=50)
print("    文字ではないレイヤー：", lines[0])
check(st != OK, "文字ではないレイヤーは断った")
st, lines = run(IMG, [txt, bg], style="arch", bend=50)
print("    2 つ選んだ：", lines[0])
check(st != OK, "2 つ選んだときは断った")
cfg = Gimp.get_pdb().lookup_procedure(PROC).create_config()
cfg.set_property("bend", 150)
print(f"    強さの欄に 150 を入れて読み返すと：{cfg.get_property('bend')}")
check(cfg.get_property("bend") != 150, "強さ 150 は、GIMP が設定の欄に入れなかった（このツールの -100〜100 の確かめは単体テスト）")
sp = Gimp.TextLayer.new(IMG, "   ", BOLD, 40.0, Gimp.Unit.pixel())
IMG.insert_layer(sp, None, 0)
st, lines = run(IMG, [sp], style="arch", bend=50)
print("    空白だけの文字：", lines[0])
check(st != OK, "形のない文字は断った")
IMG.remove_layer(sp)
check(len(IMG.get_layers()) == n and sel() == "(10, 10)-(60, 60)", "断ったときは、レイヤーを足さず、選択範囲も変えていない")
IMG.delete()

print("失敗 1：辺を切らずに、点だけを動かした")
cjk = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
if cjk is None:
    print("    （日本語のフォントがないので飛ばしました）")
else:
    im = Gimp.Image.new(600, 300, Gimp.ImageBaseType.RGB)
    t = Gimp.TextLayer.new(im, "一", cjk, 200.0, Gimp.Unit.pixel())
    im.insert_layer(t, None, 0)
    strokes = [(warptext.triplets(f), c) for _k, f, c in
               (Gimp.Path.new_from_text_layer(im, t).stroke_get_points(s) for s in Gimp.Path.new_from_text_layer(im, t).get_strokes())]
    for label, step in (("点だけ動かす", 1e9), ("辺を切ってから", warptext.STEP)):
        ws, box, nb = warptext.warp_strokes(strokes, "arch", 50, step=step)
        n_pts = sum(len(tr) for tr, _c in ws)
        print(f"    {label}：点 {n_pts} 個・形の上の端 {box[1]:.1f} → {nb[1]:.1f}（{nb[1] - box[1]:+.1f}px）")
    im.delete()

print("失敗 2：円弧を、上下にずらすだけで作った")
box = (0.0, 0.0, 400.0, 80.0)
for style in ("arch", "arc"):
    a = warptext.warp_point((0.0, 80.0), box, style, 0.6)
    b = warptext.warp_point((0.0, 0.0), box, style, 0.6)
    lean = math.degrees(math.atan2(a[0] - b[0], a[1] - b[1]))
    print(f"    {warptext.LABELS[style]}：左の端の縦の線の傾き {abs(lean):.1f}°")

print("失敗 3：文字の形を選択範囲にして塗り、選択範囲を戻さなかった")
im, _bg, t = scene()
IMG = im
before = sel()
p = Gimp.Path.new_from_text_layer(im, t)
im.insert_path(p, None, 0)
im.select_item(Gimp.ChannelOps.REPLACE, p)
print(f"    選択範囲：前 {before}・あと {sel()}・パスの数 {len(im.get_paths())}")
im.delete()

print("記事の画像：白い紙の上の「GIMP MAGAZINE」を、アーチ・強さ 40 にした前とあと")
sc = Gimp.Image.new(800, 300, Gimp.ImageBaseType.RGB)
paper = Gimp.Layer.new(sc, "紙", 800, 300, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sc.insert_layer(paper, None, 0)
paper.fill(Gimp.FillType.WHITE)
tt = Gimp.TextLayer.new(sc, "GIMP MAGAZINE", BOLD, 72.0, Gimp.Unit.pixel())
sc.insert_layer(tt, None, 0)
tt.set_color(Gegl.Color.new("#c0392b"))
tt.set_offsets((800 - tt.get_width()) // 2, 150)
shots = OUT / "warp_photo"
shots.mkdir(exist_ok=True)
d0 = sc.duplicate()
gimp_io.export_image(d0, shots / "step03-warptext-before.png", "png")
d0.delete()
st, lines = run(sc, [tt], style="arch", bend=40)
print("   ", lines[0])
d1 = sc.duplicate()
gimp_io.export_image(d1, shots / "step03-warptext-after.png", "png")
d1.delete()
check(st == OK and (shots / "step03-warptext-after.png").exists(), "前とあとの画像を 2 枚書き出した（800×300、このツールの本当の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    for f in shots.glob("step03-warptext-*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
sc.delete()
print("GPM-TEST-OK")
