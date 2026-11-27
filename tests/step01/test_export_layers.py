# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-8 レイヤーをファイルへ書き出し）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from pathlib import Path
from gi.repository import Gegl
from gpm_core import gimp_io

PROC = "plug-in-gpm-export-layers"
OK = Gimp.PDBStatusType.SUCCESS
img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)


def add(name, w, h, x, y, color, parent=None, visible=True):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, parent, 0)
    l.set_offsets(x, y)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    l.set_visible(visible)
    return l


# 下から順に重ねる。名前には、わざと危ないものを入れる
add("背景", 400, 300, 0, 0, "#ffffff")
g = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(g, None, 0)
add("../../evil", 50, 40, 10, 10, "#ff0000", g)
add("顔", 60, 30, 300, 200, "#00ff00", g)
add("CON", 40, 40, 200, 20, "#ffff00")
add("Logo", 500, 50, -20, 100, "#0000ff")          # キャンバスからはみ出す
add("logo", 30, 30, 50, 250, "#00ffff")            # 大文字小文字だけが違う
add('=HYPERLINK("http://example.invalid")', 20, 20, 360, 10, "#ff00ff")
add("外", 10, 10, 1000, 1000, "#000000")           # キャンバスの外
add("非表示", 20, 20, 0, 0, "#888888", visible=False)
names_before = [(l.get_name(), l.get_visible()) for l in img.get_layers()]

base = OUT / "export-layers"
base.mkdir()


def outdir(name):
    d = base / name
    d.mkdir()
    return d


print("1回目：一番上の階層ごと・番号なし・レイヤーの大きさで切り抜く")
d1 = outdir("top")
st = run_proc(PROC, image=img, output_folder=d1, format="png", unit="top", fit="layer",
              visible_only=True, numbered=False)
check(st == OK, "実行が成功した")
rows = read_report(d1 / "gpm-export-layers-report.csv")
for r in rows:
    print("   ", r)
files = sorted(p.name for p in d1.iterdir())
print("    ファイル:", files)
check("_CON.png" in files and "CON.png" not in files, "Windows の予約名 CON は _CON にした")
check("logo.png" in files and "Logo_2.png" in files, "logo と Logo は、別のファイル名（Logo_2）にした")
check("=HYPERLINK(_http___example.invalid_).png" in files, "ファイル名に使えない記号は _ にした")
check(not any("evil" in f for f in files), "一番上の階層ごとなので、グループの中身は1枚にまとまった")
check("グループ.png" in files and "背景.png" in files, "グループと背景を書き出した")
check("非表示.png" not in files, "見えないレイヤーは書き出さなかった")
res = {r[0]: r for r in rows[1:]}
check(res["外"][1] == "飛ばした", "キャンバスの外にあるレイヤーは飛ばした")
check(any(r[0].startswith("'=HYPERLINK") for r in rows[1:])
      and not any(c.startswith("=") for r in rows for c in r), "一覧の =HYPERLINK… の名前は、式として動かないよう ' をつけた")
e = load(d1 / "Logo_2.png")
check((e.get_width(), e.get_height()) == (400, 50), "はみ出したレイヤーは、キャンバスの中だけ（400x50）")
e.delete()
e = load(d1 / "グループ.png")
check((e.get_width(), e.get_height()) == (350, 220), "グループは中身の範囲で1枚（350x220）")
e.delete()

print("2回目：グループの中まで・番号あり")
d2 = outdir("leaf")
st = run_proc(PROC, image=img, output_folder=d2, format="png", unit="leaf", fit="layer",
              visible_only=True, numbered=True)
check(st == OK, "実行が成功した")
files = sorted(p.name for p in d2.iterdir())
print("    ファイル:", files)
check("07-グループ-_.._.._evil.png" in files or any(f.endswith("グループ-.._.._evil.png") for f in files),
      "../../evil は、フォルダの区切りを _ にした名前になった")
check(all(Path(f).parent == Path(".") for f in files), "どのファイルも保存先の直下にある")
outside = [p for p in base.parent.rglob("*evil*") if d2 not in p.parents]
check(outside == [], "保存先の外に evil という名前のファイルはできていない")

print("3回目：キャンバスの大きさのまま・JPEG")
d3 = outdir("canvas")
st = run_proc(PROC, image=img, output_folder=d3, format="jpeg", unit="top", fit="canvas",
              visible_only=True, numbered=True)
check(st == OK, "実行が成功した")
jpgs = sorted(d3.glob("*.jpg"))
sizes = set()
for p in jpgs:
    e = load(p); sizes.add((e.get_width(), e.get_height())); e.delete()
check(sizes == {(400, 300)}, "どれもキャンバスと同じ 400x300")
e = load(next(p for p in jpgs if p.name.endswith("CON.jpg")))
px = e.get_layers()[0].get_pixel(5, 5).get_rgba()
check(min(px[0], px[1], px[2]) > 0.95, "JPEG では、透明だった所は白になった")
px = e.get_layers()[0].get_pixel(210, 30).get_rgba()
check(px[0] > 0.9 and px[1] > 0.9 and px[2] < 0.1, "CON の黄色は、元と同じ位置にある")
e.delete()

print("4回目：見えないレイヤーも含める")
d4 = outdir("all")
run_proc(PROC, image=img, output_folder=d4, format="png", unit="top", fit="layer",
         visible_only=False, numbered=False)
check((d4 / "非表示.png").exists(), "見えないレイヤーも書き出した")
check([(l.get_name(), l.get_visible()) for l in img.get_layers()] == names_before,
      "開いている画像のレイヤーと表示は、変わっていない")

print("断る場面")
many = Gimp.Image.new(10, 10, Gimp.ImageBaseType.RGB)
for i in range(501):
    l = Gimp.Layer.new(many, f"L{i}", 1, 1, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    many.insert_layer(l, None, 0)
d5 = outdir("many")
check(run_proc(PROC, image=many, output_folder=d5, format="png", unit="top", fit="layer",
               visible_only=True, numbered=True) != OK, "501枚のレイヤーは断った")
check(list(d5.iterdir()) == [], "断ったときは、1枚も書き出していない")
many.delete()
check(run_proc(PROC, image=img, format="png") != OK, "保存先を選ばなければ断った")
img.delete()
print("GPM-TEST-OK")
