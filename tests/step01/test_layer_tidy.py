# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-18 レイヤーパネルの整理）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl

PROC = "plug-in-gpm-layer-tidy"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("layer-tidy")
W, H = 200, 150


def new_layer(img, name, parent=None, alpha=True):
    t = Gimp.ImageType.RGBA_IMAGE if alpha else Gimp.ImageType.RGB_IMAGE
    layer = Gimp.Layer.new(img, name, W, H, t, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, parent, 0)
    layer.fill(Gimp.FillType.TRANSPARENT if alpha else Gimp.FillType.WHITE)
    return layer


def paint(img, layer, x, y, w, h, color):
    Gimp.context_push()
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)


def sample():
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    new_layer(img, "背景", alpha=False)
    hidden = new_layer(img, "メモ")
    paint(img, hidden, 0, 0, 20, 20, "#808080")
    hidden.set_visible(False)
    g1 = Gimp.GroupLayer.new(img, "人物")
    img.insert_layer(g1, None, 0)
    faint = new_layer(img, "下書き", g1)
    buf = faint.get_buffer()
    buf.set(Gegl.Rectangle.new(5, 5, 1, 1), "R'G'B'A u8", bytes([0, 0, 0, 1]))   # 透明度 1 の点が1つだけ
    buf.flush()
    g2 = Gimp.GroupLayer.new(img, "飾り")
    img.insert_layer(g2, None, 0)
    new_layer(img, "レイヤー のコピー", g2)
    locked = new_layer(img, "レイヤー #2")
    locked.set_lock_content(True)
    font = Gimp.context_get_font()
    empty_text = Gimp.TextLayer.new(img, "", font, 20.0, Gimp.Unit.pixel())
    img.insert_layer(empty_text, None, 0)
    t = Gimp.TextLayer.new(img, "夏のセール\n50%OFF\u202e", font, 20.0, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_name("テキストレイヤー")
    two = new_layer(img, "Layer copy")
    paint(img, two, 10, 10, 30, 30, "#0000FF")
    paint(img, two, 50, 10, 30, 30, "#FFFF00")
    red = new_layer(img, "レイヤー #1")
    paint(img, red, 100, 50, 40, 40, "#E00000")
    new_layer(img, "ロゴ")
    new_layer(img, "レイヤー")
    return img


def run_get(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, os.PathLike):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def tree(img):
    out = []

    def visit(items, depth):
        for l in items:
            out.append("  " * depth + l.get_name())
            if l.is_group():
                visit(l.get_children(), depth + 1)
    visit(img.get_layers(), 0)
    return out


img = sample()
before = tree(img)
print("整理する前のレイヤー（上から）:")
for n in before:
    print("    " + n)
img.select_rectangle(Gimp.ChannelOps.REPLACE, 1, 2, 3, 4)
n_images = len(Gimp.get_images())

print("0回目：一覧だけ（最初の値）")
st, res = run_get(img, output_folder=dst)
rows = read_report(dst / "gpm-layer-tidy-report.csv")
for r in rows:
    print("    " + " | ".join(r))
check(st == OK and tree(img) == before, "一覧だけのときは、レイヤーを何も変えていない")
ok, ne, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
check((ne, x1, y1, x2, y2) == (True, 1, 2, 4, 6), "開いている画像の選択範囲も、そのまま")
act = {r[1]: (r[2], r[3]) for r in rows[1:]}
check(act["レイヤー"][0] == "消す" and act["ロゴ"][0] == "消す", "透明な画素だけのレイヤーは、名前にかかわらず「消す」")
check(act["下書き"][0] == "そのまま", "透明度 1 の点が1つでもあれば、空ではない")
check(act["レイヤー のコピー"][0] == "消す" and act["飾り"][0] == "消す", "空のレイヤーだけのグループは、中を消すと空になるので「消す」")
check(act["レイヤー #2"] == ("そのまま", ""), "鍵のかかったレイヤーは、空でもそのまま")
check(act["レイヤー #1"] == ("名前を変える", "ベタ #E00000"), "1色だけのレイヤーは、色から名前をつけた")
check(act["Layer copy"] == ("名前を変える", "絵 200x150"), "色がいくつもあるレイヤーは、大きさから名前をつけた")
check(act["テキストレイヤー"] == ("名前を変える", "文字：夏のセール 50%OFF"), "文字のレイヤーは、文字から（改行は空白、U+202E は取った）")
check(act["背景"][0] == "そのまま" and act["メモ"][0] == "そのまま", "「背景」と、隠れているが中身のあるレイヤーは、そのまま")
check(len(Gimp.get_images()) == n_images, "画像は増えていない")

print("1回目：コピーを整理")
st, res = run_get(img, mode="copy")
after = tree(res)
print("    整理したコピー:", after)
check(st == OK and res.get_id() != img.get_id() and tree(img) == before, "新しい画像を作り、開いている画像は変えていない")
check(after == ["ベタ #E00000", "絵 200x150", "文字：夏のセール 50%OFF", "レイヤー #2", "人物", "  下書き", "メモ", "背景"],
      "空の4枚と空のグループを消し、自動の名前を3枚つけ直した")
res.delete()

print("2回目：この画像を整理・名前は変えない")
st, res = run_get(img, mode="apply", rename=False)
print("    整理した画像:", tree(img))
check(st == OK and res.get_id() == img.get_id(), "開いている画像そのものを整理した")
check(tree(img) == ["レイヤー #1", "Layer copy", "テキストレイヤー", "レイヤー #2", "人物", "  下書き", "メモ", "背景"],
      "空のものだけ消し、名前は変えなかった")

print("3回目：同じ名前になるとき")
img2 = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
for name in ("レイヤー", "Layer"):
    paint(img2, new_layer(img2, name), 0, 0, 10, 10, "#E00000")
st, res = run_get(img2, mode="apply")
print("    名前:", tree(img2))
check(st == OK and sorted(tree(img2)) == ["ベタ #E00000", "ベタ #E00000 #1"], "同じ名前は、GIMP が「#1」をつけて分けた")

print("4回目：空のレイヤーが1枚だけの画像")
img3 = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
new_layer(img3, "レイヤー")
st, res = run_get(img3, mode="apply")
check(st == OK and tree(img3) == ["レイヤー"], "最後の1枚は消さなかった")

print("5回目：位置の鍵・表示の鍵")
img5 = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
new_layer(img5, "背景", alpha=False)
new_layer(img5, "レイヤー #3").set_lock_position(True)
new_layer(img5, "レイヤー #4").set_lock_visibility(True)
new_layer(img5, "レイヤー")
st, res = run_get(img5, mode="apply")
print("    名前:", tree(img5))
check(st == OK and tree(img5) == ["レイヤー #4", "レイヤー #3", "背景"], "位置の鍵・表示の鍵のレイヤーも、空でもそのまま（鍵のないものだけ消した）")
img5.delete()

print("比べるため：選択範囲があるまま、透明度のヒストグラムで調べる（プラグインは使わない）")
img4 = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
red4 = new_layer(img4, "赤")
paint(img4, red4, 100, 50, 40, 40, "#E00000")
full = red4.histogram(Gimp.HistogramChannel.ALPHA, 0.0, 1.0)[1]
img4.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 10, 10)
part = red4.histogram(Gimp.HistogramChannel.ALPHA, 0.0, 1.0)[1]
print(f"    透明度の平均：選択なし {full:.2f}／左上 10x10 を選んだまま {part:.2f}")
check(full > 0 and part == 0.0, "選択範囲があると、中身のあるレイヤーも「空」に見える（だから複製で調べる）")
img4.delete()

print("断る場面")
big = Gimp.Image.new(4, 4, Gimp.ImageBaseType.RGB)
for i in range(2001):
    big.insert_layer(Gimp.Layer.new(big, "x", 1, 1, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL), None, 0)
check(run_get(big, mode="apply")[0] != OK and len(big.get_layers()) == 2001, "2001枚のレイヤーは断り、何も消さなかった")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
