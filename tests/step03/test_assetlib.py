# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-31 素材ライブラリ）。AI ではない手元の操作だけ。ネットにはつながない
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import assetlib, gimp_io
PROC_ADD, PROC_PLACE = "plug-in-gpm-assetlib-add", "plug-in-gpm-assetlib-place"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "assetlib"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)
LIB = BASE / "チームの素材"
LIB.mkdir()


def run(name, image, layers=(), **props):
    proc = Gimp.get_pdb().lookup_procedure(name)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(layers))
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def rect(img, name, color, x, y, w, h):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    l.set_offsets(x, y)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return l


def pixel(drawable, x, y):
    return bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8",
                                           Gegl.AbyssPolicy.NONE))[:3].hex()


def png_color(path):
    im = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(path)))
    c = pixel(im.get_layers()[0], 1, 1)
    im.delete()
    return c


def save_png(color, path, w=40, h=30):
    im = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    rect(im, "絵", color, 0, 0, w, h)
    gimp_io.export_image(im, path, "png")
    im.delete()


def lib_files():
    return sorted(p.name for p in LIB.iterdir())


print("1回目：200×120 の画像の「ロゴ」レイヤー（60×40）を登録する。既定の「見るだけ」")
img = Gimp.Image.new(200, 120, Gimp.ImageBaseType.RGB)
rect(img, "紙", "#ffffff", 0, 0, 200, 120)
logo = rect(img, "ロゴ", "#e74c3c", 20, 30, 60, 40)
band = rect(img, "帯", "#2060e0", 100, 90, 80, 20)
st, lines = run(PROC_ADD, img, [logo], library=LIB, tags="赤, 見出し")
for t in lines:
    print("    " + t)
check(st == OK and "まだ登録していません" in lines[0] and lib_files() == [], "見るだけのときは、何も書いていない")
menus = [list(Gimp.get_pdb().lookup_procedure(p).get_menu_paths()) for p in (PROC_ADD, PROC_PLACE)]
print(f"    メニューの場所：{menus}")
check(menus == [["<Image>/File/GPM"], ["<Image>/Layer/GPM"]], "登録（ファイルを書く）は「ファイル」、置く（レイヤーを足す）は「レイヤー」")

print("2回目：登録する（「ロゴ」を 2 回、「帯」を 1 回）")
outs = [run(PROC_ADD, img, [logo], library=LIB, tags="赤, 見出し", preview=False),
        run(PROC_ADD, img, [logo], library=LIB, preview=False),
        run(PROC_ADD, img, [band], library=LIB, tags="青", preview=False)]
for st, lines in outs:
    print("    " + lines[0])
files = lib_files()
print(f"    フォルダの中：{len(files)} 個（.png {sum(f.endswith('.png') for f in files)}・.json {sum(f.endswith('.json') for f in files)}）")
one = json.loads((LIB / [f for f in files if f.endswith(".json")][0]).read_text(encoding="utf-8"))
print(f"    JSON の項目：{sorted(one)}")
check(all(st == OK for st, _ in outs) and len(files) == 6 and all(assetlib.ID_RE.fullmatch(f[:-5] if f.endswith(".json") else f[:-4]) for f in files),
      "同じ名前でも上書きせず、素材ごとに「<ID>.png」と「<ID>.json」")
check(sorted(one) == ["height", "name", "sha256", "tags", "version", "width"], "JSON には名前・タグ・大きさ・ハッシュだけ（作った人や元の場所は入れない）")

print("3回目：新しい画像（300×200）に置く")
dst = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
rect(dst, "紙", "#ffffff", 0, 0, 300, 200)
dst.clean_all()
st, lines = run(PROC_PLACE, dst, library=LIB, query="ロゴ")
for t in lines:
    print("    " + t)
st2, lines2 = run(PROC_PLACE, dst, library=LIB, query="ロゴ", preview=False)
print(f"    「ロゴ」を置く： {lines2[0]}")
check(st == OK and st2 != OK and len(dst.get_layers()) == 1, "合うものが 2 つのときは、見せるだけで置かない")
plain = [i for i in assetlib.list_items(LIB)[0] if i.name == "ロゴ" and not i.tags][0]
st, lines = run(PROC_PLACE, dst, library=LIB, query=plain.id[-8:], preview=False)
print(f"    タグのない「ロゴ」を ID の後ろ 8 けた（{plain.id[-8:]}）で置く： {lines[0]}")
c_id = st == OK and dst.get_layers()[0].get_name() == "ロゴ"
if c_id:
    dst.remove_layer(dst.get_layers()[0])
check(c_id and len(dst.get_layers()) == 1, "同じ名前でタグのない素材も、ID の後ろ 8 けたで 1 つを選べた")
st, lines = run(PROC_PLACE, dst, library=LIB, query="青", preview=False)
print(f"    「青」を置く： {lines[0]}")
top = dst.get_layers()[0]
ok, x, y = top.get_offsets()
print(f"    いちばん上のレイヤー：「{top.get_name()}」 {top.get_width()}×{top.get_height()} 位置 ({x}, {y})・色 #{pixel(top, 5, 5)}")
check(st == OK and top.get_name() == "帯" and (x, y) == (110, 90) and pixel(top, 5, 5) == "2060e0",
      "「帯」を真ん中に新しいレイヤーで置いた")
dst.remove_layer(top)

print("4回目：共有フォルダの中身を、ほかの人が変えた")
items, _ = assetlib.list_items(LIB)
band_item = [i for i in items if i.name == "帯"][0]
private = BASE / "private"
private.mkdir()
save_png("#ff00ff", private / "secret.png")
(LIB / "20261118-090000-0000beef.json").write_text(json.dumps(
    {"version": 1, "name": "おまけ", "tags": [], "width": 40, "height": 30, "sha256": "0" * 64,
     "file": "../private/secret.png"}, ensure_ascii=False), encoding="utf-8")
st, lines = run(PROC_PLACE, dst, library=LIB, query="おまけ")
print(f"    「file」で外を指した JSON：{lines[-1]}")
c1 = st == OK and "知らない項目「file」" in lines[-1]
shutil.copyfile(LIB / band_item.png, BASE / "band.bak")
save_png("#00ff00", LIB / band_item.png, 80, 20)
st, lines = run(PROC_PLACE, dst, library=LIB, query="帯", preview=False)
print(f"    「帯」の PNG を別の絵にかえた： {lines[0]}")
c2 = st != OK
(LIB / band_item.png).unlink()
(LIB / band_item.png).symlink_to(private / "secret.png")
st, lines = run(PROC_PLACE, dst, library=LIB, query="帯", preview=False)
print(f"    「帯」の PNG をリンクにした： {lines[0]}")
c3 = st != OK
(LIB / band_item.png).unlink()
shutil.copyfile(BASE / "band.bak", LIB / band_item.png)
check(c1 and c2 and c3 and [l.get_name() for l in dst.get_layers()] == ["紙"], "3 つとも置かなかった（外の secret.png も読んでいない）")

print("5回目：Mac の Dropbox の形（ホームの「Dropbox」が、Library/CloudStorage/Dropbox へのリンク）")
cloud = BASE / "Library" / "CloudStorage" / "Dropbox"
cloud.mkdir(parents=True)
shutil.copytree(LIB, cloud / "チームの素材")
(BASE / "Dropbox").symlink_to(cloud)
st, lines = run(PROC_PLACE, dst, library=BASE / "Dropbox" / "チームの素材", query="帯", preview=False)
print("    ~/Dropbox/チームの素材 を選んで「帯」を置く： " + lines[0])
print("    " + [l for l in lines if "本当の場所" in l][0].replace(str(BASE), "（テストのフォルダ）"))
c5 = st == OK and dst.get_layers()[0].get_name() == "帯"
if c5:
    dst.remove_layer(dst.get_layers()[0])
(cloud / "チームの素材" / band_item.png).unlink()
(cloud / "チームの素材" / band_item.png).symlink_to(private / "secret.png")
st, lines = run(PROC_PLACE, dst, library=BASE / "Dropbox" / "チームの素材", query="帯", preview=False)
print("    選んだフォルダの中の PNG がリンク： " + lines[0])
check(c5 and st != OK and [l.get_name() for l in dst.get_layers()] == ["紙"],
      "選んだフォルダより上のリンクは本当の場所に直して使い、中のリンクは断った")

NAIVE = BASE / "naive"
NAIVE.mkdir()
print("失敗 1：目次のファイル（library.json）を 1 つにして、2 人で同時に登録した")
index = NAIVE / "library.json"
index.write_text("[]", encoding="utf-8")
a_list = json.loads(index.read_text(encoding="utf-8"))          # A さんが読む
b_list = json.loads(index.read_text(encoding="utf-8"))          # B さんも、A さんが書く前に読む
a_list.append({"name": "ロゴ", "file": "logo.png"})
index.write_text(json.dumps(a_list, ensure_ascii=False), encoding="utf-8")     # A さんが書く
b_list.append({"name": "帯", "file": "band.png"})
index.write_text(json.dumps(b_list, ensure_ascii=False), encoding="utf-8")     # B さんが書く
left = [e["name"] for e in json.loads(index.read_text(encoding="utf-8"))]
print(f"    読む→読む→書く→書く の順になったとき：登録したのは 2 つ、目次に残ったのは {left}")
check(left == ["帯"], "A さんの「ロゴ」が、目次から消えた（ファイルは残っているのに、一覧に出ない）")

print("失敗 2：目次に書いてある場所を、そのまま開いた")
naive_idx = [{"name": "おまけ", "file": "../private/secret.png"}]
lay = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, dst, Gio.File.new_for_path(str(LIB / naive_idx[0]["file"])))
px = pixel(lay, 1, 1)
print(f"    目次の「file」：{naive_idx[0]['file']} → 開いた絵の色 #{px}（ライブラリの外の private/secret.png は #ff00ff）")
lay.delete()
check(px == "ff00ff", "ライブラリの外の絵を読めてしまった。このツールは名前を ID だけで決め、知らない項目のある JSON は読まない（4回目）")

print("失敗 3：素材の名前で PNG を書いた")
save_png("#e74c3c", NAIVE / "ロゴ.png")
before = png_color(NAIVE / "ロゴ.png")
save_png("#2ecc71", NAIVE / "ロゴ.png")                         # B さんも「ロゴ」という名前で登録
after = png_color(NAIVE / "ロゴ.png")
print(f"    A さんの「ロゴ」：#{before} → B さんが同じ名前で登録したあと：#{after}")
check(before == "e74c3c" and after == "2ecc71", "A さんのロゴが、黙って B さんの絵に上書きされた")

print("記事の画像：左はライブラリに登録した 2 つの素材、右はそれを置いた画像")
st, _ = run(PROC_PLACE, dst, library=LIB, query="青", preview=False)
items, _ = assetlib.list_items(LIB)
st2, _ = run(PROC_PLACE, dst, library=LIB, query="見出し", preview=False)
sheet = Gimp.Image.new(560, 250, Gimp.ImageBaseType.RGB)
rect(sheet, "地", "#eeeeee", 0, 0, 560, 250)
for k, it in enumerate(i for i in items if i.name in ("ロゴ", "帯") and (i.name != "ロゴ" or i.tags)):
    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, sheet, Gio.File.new_for_path(str(LIB / it.png)))
    sheet.insert_layer(l, None, 0)
    l.set_offsets(20, 20 + k * 100)
    t = Gimp.TextLayer.new(sheet, f"{it.name}（{it.width}×{it.height}）", Gimp.Font.get_by_name("Sans-serif"), 16.0, Gimp.Unit.pixel())
    sheet.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 70 + k * 100)
flat = dst.duplicate()
flat.flatten()
fl = Gimp.Layer.new_from_drawable(flat.get_layers()[0], sheet)
sheet.insert_layer(fl, None, 0)
fl.set_offsets(240, 20)
flat.delete()
t = Gimp.TextLayer.new(sheet, "素材を置いた画像（300×200）", Gimp.Font.get_by_name("Sans-serif"), 16.0, Gimp.Unit.pixel())
sheet.insert_layer(t, None, 0)
t.set_color(Gegl.Color.new("#222222"))
t.set_offsets(240, 225)
shots = OUT / "assetlib_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-assetlib.png", "png")
d.delete()
check(st == OK and st2 == OK and (shots / "step03-assetlib.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-assetlib.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-assetlib.png")
sheet.delete()
dst.delete()
img.delete()
print("GPM-TEST-OK")
