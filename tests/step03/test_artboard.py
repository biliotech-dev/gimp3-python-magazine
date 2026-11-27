# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-15 アートボード）。AI ではない手元の計算だけ
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl
from gpm_core import gimp_io
ADD, EXPORT = "plug-in-gpm-artboard-add", "plug-in-gpm-artboard-export"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "board"
DST = BASE / "out"
DST.mkdir(parents=True)


def run(name, image, **props):
    proc = Gimp.get_pdb().lookup_procedure(name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def rgb_at(img, x, y):
    lay = img.get_layers()[0]
    ox, oy = lay.get_offsets()[1:]
    return tuple(lay.get_buffer().get(Gegl.Rectangle.new(x - ox, y - oy, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def show(lines):
    for t in lines:
        print("   ", t)


img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
print("400×300 の空の画像に、アートボードを 3 枚足す")
print("1回目：アートボードを足す")
for preset, nm in (("square", "Instagram 投稿"), ("x-card", "X のカード"), ("story", "../ポスター")):
    st, lines = run(ADD, img, preset=preset, board_name=nm)
    show(lines)
check(st == OK and (img.get_width(), img.get_height()) == (3560, 1920), "右に並べて、キャンバスを 3560×1920 に広げた")
groups = {g.get_name(): g for g in img.get_layers()}
ig, xc = groups["Instagram 投稿"], groups["X のカード"]
gimp_io.add_rect_layer(img, ig, "赤い四角", 440, 440, 200, 200, "#DC2828")
t = Gimp.TextLayer.new(img, "SALE", Gimp.Font.get_by_name("Sans-serif Bold"), 160.0, Gimp.Unit.pixel())
img.insert_layer(t, ig, 0)
t.set_offsets(800, 100)                                   # 右にはみ出す文字
gimp_io.add_rect_layer(img, xc, "青い四角", 1300, 100, 300, 300, "#2840DC")
gimp_io.add_rect_layer(img, xc, "はみ出した緑", 1000, 500, 300, 100, "#28B43C")   # 左のアートボードに入りこむ
memo = gimp_io.add_rect_layer(img, ig, "メモ（見せない）", 100, 900, 100, 100, "#FF00FF")
memo.set_visible(False)
hide = Gimp.GroupLayer.new(img, "没案")
img.insert_layer(hide, None, 0)
gimp_io.add_rect_layer(img, hide, "台紙", 0, 1200, 300, 300, "#FFFFFF")
hide.set_visible(False)
print(f"    中身：Instagram 投稿に赤い四角と「SALE」（右へはみ出す）、X のカードに青い四角と、左へはみ出した緑。隠したメモのレイヤーと、見えない「没案」のグループも 1 つずつ")

print("2回目：アートボードを書き出す")
n_layers = len(img.get_layers())
st, lines = run(EXPORT, img, output_folder=DST)
show(lines)
outs = sorted(p.name for p in DST.iterdir())
check(st == OK and outs == ["Instagram 投稿.png", "X のカード.png", "__ポスター.png"], "見えている 3 枚を、グループの名前で書き出した")
info = {}
for n in outs:
    im = load(DST / n)
    info[n] = im
    print(f"    {n}：{im.get_width()}×{im.get_height()}")
check([(info[n].get_width(), info[n].get_height()) for n in outs] == [(1080, 1080), (1200, 675), (1080, 1920)],
      "どれも台紙の大きさ（はみ出した文字で大きくならない）")
a = info["Instagram 投稿.png"]
red, green_spot, memo_spot = rgb_at(a, 540, 540), rgb_at(a, 1050, 550), rgb_at(a, 150, 950)
x = info["X のカード.png"]
blue, green_x = rgb_at(x, 270, 250), rgb_at(x, 20, 550)
print(f"    Instagram 投稿：真ん中 {red}・緑が入りこむ場所 {green_spot}・隠したメモの場所 {memo_spot}")
print(f"    X のカード：青い四角 {blue}・左の端 {green_x}")
check(red == (220, 40, 40) and green_spot == (255, 255, 255), "Instagram 投稿に、となりの緑は入っていない")
check(memo_spot == (255, 255, 255), "隠したレイヤーは、書き出しに入っていない")
check(blue == (40, 64, 220) and green_x == (40, 180, 60), "X のカードには、自分の緑が左の端に入っている")
for im in info.values():
    im.delete()
check(len(img.get_layers()) == n_layers and (img.get_width(), img.get_height()) == (3560, 1920),
      "開いている画像は、レイヤーもキャンバスも変えていない")

print("3回目：同じフォルダに、もう一度書き出す")
st, lines = run(EXPORT, img, output_folder=DST)
show(lines[1:2])
check(st == OK and (DST / "Instagram 投稿 (2).png").exists(), "上書きしないで、別の名前にした")

print("4回目：断る場面")
empty = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(empty, None, "背景", 0, 0, 100, 100, "#808080")
st, lines = run(EXPORT, empty, output_folder=DST)
print("    グループのない画像：", lines[0])
check(st != OK, "グループがなければ断った")
g2 = Gimp.GroupLayer.new(empty, "台紙なし")
empty.insert_layer(g2, None, 0)
inner = Gimp.GroupLayer.new(empty, "中のグループ")
empty.insert_layer(inner, g2, 0)
gimp_io.add_rect_layer(empty, inner, "四角", 0, 0, 10, 10, "#000000")
n_before = len(list(DST.iterdir()))
st, lines = run(EXPORT, empty, output_folder=DST)
print("    いちばん下がグループ：", lines[0])
check(st != OK, "台紙のないグループは断った")
empty.remove_layer(g2)
g3 = Gimp.GroupLayer.new(empty, "長すぎる")
empty.insert_layer(g3, None, 0)
gimp_io.add_rect_layer(empty, g3, "台紙", 0, 0, 13000, 10, "#FFFFFF")
st, lines = run(EXPORT, empty, output_folder=DST)
print("    幅 13000 の台紙：", lines[0])
check(st != OK and len(list(DST.iterdir())) == n_before, "大きすぎる台紙は、1 枚も書き出す前に断った")
os.symlink(DST, BASE / "link-out")
st, lines = run(EXPORT, img, output_folder=BASE / "link-out")
print("    リンクのフォルダ：", lines[0])
check(st != OK, "リンク（シンボリックリンク）のフォルダは断った")
empty.delete()

print("失敗 1：グループの大きさで、アートボードの四角を決めた")
print(f"    Instagram 投稿のグループ：{ig.get_width()}×{ig.get_height()}（台紙は 1080×1080）")
print(f"    X のカードのグループ：{xc.get_width()}×{xc.get_height()}（位置 {xc.get_offsets()[1]},{xc.get_offsets()[2]}。台紙は 1200×675、位置 1180,0）")

print("失敗 2：となりのアートボードを残したまま、台紙の四角で切った")
dup = img.duplicate()
dup.resize(1080, 1080, 0, 0)
gimp_io.flatten_onto(dup, "#000000")
print(f"    Instagram 投稿の、緑が入りこむ場所：{rgb_at(dup, 1050, 550)}")
dup.delete()

print("失敗 3：グループの名前を、そのままファイルの名前にした")
naive = DST / ("../ポスター" + ".png")
one = img.duplicate()
one.resize(100, 100, 0, 0)
one.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
gimp_io.export_image(one, naive, "png")
one.delete()
real = naive.resolve()
print(f"    書いた場所：{real.relative_to(OUT)}（書き出すフォルダは {DST.relative_to(OUT)}）")
img.delete()
print("GPM-TEST-OK")
