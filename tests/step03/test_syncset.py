# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-35 設定を同期）。AI ではない手元の操作だけ。ネットにはつながない
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import action, gimp_io, syncset
PROC = "plug-in-gpm-syncset"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "sync"
BASE.mkdir()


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


def go(image, layers, **props):
    """見るだけで一覧を確かめてから、同じ設定で写す（ツールは、見るだけの一覧と同じときだけ写す）。"""
    run(image, layers, **props)
    return run(image, layers, preview=False, **props)


def photo(name, color, w=160, h=100, folder=None):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    l = gimp_io.add_rect_layer(img, None, "写真", 0, 0, w, h, color)
    (folder or BASE).mkdir(parents=True, exist_ok=True)
    img.set_file(Gio.File.new_for_path(str((folder or BASE) / name)))
    img.set_selected_layers([l])
    return img, l


def add(layer, op, title, **props):
    f = Gimp.DrawableFilter.new(layer, op, title)
    cfg = f.get_config()
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    f.update()
    layer.append_filter(f)
    return f


def look(img, x=80, y=50):
    d = img.duplicate()
    d.flatten()
    v = "#" + bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8",
                                                        Gegl.AbyssPolicy.NONE)).hex()
    d.delete()
    return v


def names(layer):
    return [f.get_name() for f in action.play_order(layer.get_filters())]


def source():
    img, l = photo("手本.xcf", "#808080")
    add(l, "gegl:exposure", "露光量", exposure=0.5)
    add(l, "gegl:color-temperature", "色温度", original_temperature=6500.0, intended_temperature=5000.0)
    add(l, "gegl:vibrance", "自然な彩度", vibrance=0.3)
    h = add(l, "gegl:invert-gamma", "隠した反転")
    h.set_visible(False)
    h.update()
    return img, l


src, sl = source()
a, al = photo("a.xcf", "#808080")
b, bl = photo("b.xcf", "#c08060")
add(bl, "gegl:gaussian-blur", "自分でかけたぼかし", std_dev_x=2.0, std_dev_y=2.0)
c, cl = photo("c.xcf", "#808080")
cl2 = gimp_io.add_rect_layer(c, None, "上", 0, 0, 40, 40, "#ffffff")
c.set_selected_layers([cl, cl2])
d, dl = photo("d.xcf", "#808080")
grp = Gimp.GroupLayer.new(d, "まとめ")
d.insert_layer(grp, None, 0)
d.set_selected_layers([grp])
src_look = look(src)
print(f"1回目：手本（#808080 に 露光量・色温度・自然な彩度、隠した反転）は {src_look}。a・b・c・d の 4 枚を開いておく。既定の「見るだけ」")
st, lines = run(src, [sl])
for t in lines:
    print("    " + t)
check(st == OK and "まだ写していません" in lines[0] and not names(al), "見るだけのときは、どの画像も変えていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Image/GPM"], "ほかの画像を変えるツールなので、メニューは「画像」")

print("2回目：写す（既定の「前の同期を置きかえる」）")
st, lines = run(src, [sl], preview=False)              # 1回目の見るだけと同じ一覧なので写す
for t in [lines[0]] + [t for t in lines if t.startswith("写した：")]:
    print("    " + t)
print(f"    a のフィルター：{names(al)}")
print(f"    b のフィルター：{names(bl)}")
print(f"    手本 {src_look}・a {look(a)}（同じ #808080 から）・b {look(b)}（#c08060 から）")
check(st == OK and names(al) == ["同期：露光量", "同期：色温度", "同期：自然な彩度"], "a に、あとから直せる形のまま 3 個写した（隠したものは写さない）")
check(look(a) == src_look and names(bl)[0] == "自分でかけたぼかし" and len(names(sl)) == 4,
      "同じ色の a は手本と同じ見た目。b の自分のぼかしは残し、手本は変えていない")

print("3回目：見るだけのあとで、手本の露光量を 1.0 に直して、もう一度写す")
st, lines = run(src, [sl], preview=False)
print(f"    写したあと、見るだけをせずに、もう一度写す： {lines[0]}")
c0 = st != OK
run(src, [sl])
sl.get_filters()[-1].get_config().set_property("exposure", 1.0)   # get_filters は上から。いちばん下が露光量
sl.get_filters()[-1].update()
src_look2 = look(src)
st, lines = run(src, [sl], preview=False)
print(f"    見るだけのあとで露光量を直して写す： {lines[0]}")
c0 = c0 and st != OK and names(al) == ["同期：露光量", "同期：色温度", "同期：自然な彩度"]
st, lines = go(src, [sl])
print("    見るだけのあとで写す： " + [t for t in lines if t.startswith("写した：")][0])
print(f"    a のフィルター：{names(al)}・見た目 {look(a)}（手本 {src_look2}）")
c1 = c0 and st == OK and len(names(al)) == 3 and look(a) == src_look2
st, lines = go(src, [sl], pick="1,3")
print(f"    「1,3」だけ写す：a のフィルター {names(al)}・b のフィルター {names(bl)}")
check(c1 and names(al) == ["同期：露光量", "同期：自然な彩度"] and names(bl)[0] == "自分でかけたぼかし",
      "値を直したら見るだけからやり直す。写し直しても二重にならない。番号で選べる。外すのは「同期：」だけ")

print("4回目：写さない・断る場面")
st, lines = run(src, [sl])
print("    " + "\n    ".join(t for t in lines if t.startswith("「")))
c2 = sum(1 for t in lines if "/c.xcf（ID" in t.split("：")[0] or "/d.xcf（ID" in t.split("：")[0]) == 2
cases = []
for kw, what in (({"pick": "4"}, "番号 4（写せるのは 3 個）"), ({"pick": "1;2"}, "「1;2」")):
    st, lines = run(src, [sl], **kw)
    print(f"    {what}： {lines[0]}")
    cases.append(st != OK)
e, el = photo("e.xcf", "#808080")
st, lines = run(e, [el])
print(f"    フィルターのない手本： {lines[0]}")
cases.append(st != OK)
e.delete()
st, lines = run(d, [grp])
print(f"    グループを手本に： {lines[0]}")
cases.append(st != OK)
check(c2 and all(cases), "レイヤーを 2 つ選んだ c とグループの d には写さず、4 つとも断った")

for im in (c, d):
    im.delete()

print("5回目：ロックしたレイヤー・大きすぎる画像・見るだけのあとで開いた画像・同じ名前のファイル")
al.set_lock_content(True)
huge = Gimp.Image.new(10001, 10001, Gimp.ImageBaseType.RGB)
hl = Gimp.Layer.new(huge, "写真", 10001, 10001, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
huge.insert_layer(hl, None, 0)
huge.set_selected_layers([hl])
huge.set_file(Gio.File.new_for_path(str(BASE / "huge.xcf")))
s1, s1l = photo("same.xcf", "#808080", folder=BASE / "A")
s2, s2l = photo("same.xcf", "#808080", folder=BASE / "B")
before_a = names(al)
st, lines = run(src, [sl])
for t in lines:
    if t.startswith("写す先") or "ロック" in t or "大きすぎる" in t:
        print("    " + t)
c3 = st == OK and any("ロック" in t and "/a.xcf（ID" in t for t in lines) and any("大きすぎる" in t for t in lines)
c4 = sum(1 for t in lines if t.startswith("写す先") and "same.xcf（ID" in t) == 2
late, ll = photo("後から開いた.xcf", "#808080")
st, lines = run(src, [sl], preview=False)
print(f"    見るだけのあとで「後から開いた.xcf」を開いてから写す： {lines[0]}")
c5 = st != OK and not names(ll) and not names(s1l)
st, lines = go(src, [sl])
print(f"    見るだけからやり直して写す： {lines[0]}")
print(f"    ロックした a のフィルター：{names(al)}（前 {before_a}）・ロックはそのまま：{al.get_lock_content()}")
check(c3 and c4 and names(al) == before_a and al.get_lock_content() and not names(hl),
      "ロックしたレイヤーと大きすぎる画像には写さず、理由を出した。一覧はフルパスと ID で、同じ名前の 2 つを見分けられる")
check(c5 and st == OK and names(ll) == ["同期：露光量", "同期：色温度", "同期：自然な彩度"],
      "見るだけの一覧になかった画像があると写さず、見るだけからやり直すと写した")
for im in (a, b, huge, s1, s2, late):
    im.delete()

print("失敗 1：開いている画像ぜんぶに写した（手本もふくめて）")
src2, sl2 = source()
a2, al2 = photo("a.xcf", "#808080")
before = look(src2)
plan = action.plan({"steps": [s for s in (action.record_step(f.get_operation_name(), f.get_name(), f.get_opacity(),
                                                               gimp_io.filter_pspecs(f.get_operation_name()),
                                                               {p["name"]: f.get_config().get_property(p["name"])
                                                                for p in gimp_io.filter_pspecs(f.get_operation_name())
                                                                if p["type"] != "color"})[0]
                                          for f in action.play_order(sl2.get_filters()) if f.get_visible())]},
                   list(Gimp.DrawableFilter.operation_get_available()), gimp_io.filter_pspecs)
for im in Gimp.get_images():
    gimp_io.apply_filter_steps(im.get_selected_layers()[0], plan, "append")
print(f"    手本のフィルター {len(sl2.get_filters())} 個・見た目 {before} → {look(src2)}")
check(len(sl2.get_filters()) == 7 and look(src2) != before, "手本にも写って、同じ補正が 2 回かかった")

print("失敗 2：「足す」で 2 回写した")
src2.delete()
a2.delete()
src3, sl3 = source()
a3, al3 = photo("a.xcf", "#808080")
go(src3, [sl3], mode="add")
go(src3, [sl3], mode="add")
print(f"    a のフィルター {len(names(al3))} 個・見た目 {look(a3)}（手本 {look(src3)}）")
check(len(names(al3)) == 6 and look(a3) != look(src3), "同じ補正が二重にかかり、手本より明るくなった")

print("失敗 3：フィルターの名前だけ写して、設定の値を写さなかった")
a4, al4 = photo("a4.xcf", "#808080")
for f in action.play_order(sl3.get_filters()):
    if f.get_visible():
        g = Gimp.DrawableFilter.new(al4, f.get_operation_name(), f.get_name())
        g.update()
        al4.append_filter(g)
print(f"    写した先 {look(a4)}（元の色 #808080）・手本 {look(src3)}")
check(look(a4) != look(src3), "設定が最初の値のままで、手本と同じ見た目にならなかった")

print("記事の画像：左から手本、写す前の b、写したあとの b")
src5, sl5 = source()
b5, bl5 = photo("b.xcf", "#c08060")
gimp_io.add_rect_layer(b5, None, "影", 0, 60, 160, 40, "#403020")
b5.set_selected_layers([bl5])
gimp_io.add_rect_layer(src5, None, "影", 0, 60, 160, 40, "#202020")
src5.set_selected_layers([sl5])
for im in Gimp.get_images():                  # 記事の画像のための 2 枚だけを開いておく
    if im.get_id() not in (src5.get_id(), b5.get_id()):
        im.delete()
sheet = Gimp.Image.new(520, 120, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(sheet, "地", 520, 120, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.WHITE)
hold = Gimp.GroupLayer.new(sheet, "写さない")    # 記事の画像のほうは、グループを選んでおく（写す先に入らない）
sheet.insert_layer(hold, None, 0)


def paste(src_img, x):
    dd = src_img.duplicate()
    dd.flatten()
    l = Gimp.Layer.new_from_drawable(dd.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, 10)
    dd.delete()


paste(src5, 10)
paste(b5, 180)                                  # 写す前の b（写す前に貼っておく）
before_b = look(b5, 80, 20)
sheet.set_selected_layers([hold])
st, lines = go(src5, [sl5], pick="1-3")
print("    " + lines[0])
after_b = look(b5, 80, 20)
print(f"    写したあとの b：{after_b}（写す前 {before_b}）")
paste(b5, 350)
sheet.remove_layer(hold)
sheet.flatten()
shots = OUT / "syncset"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-syncset.png", "png")
sheet.delete()
check(st == OK and after_b != before_b and (shots / "step03-syncset.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-syncset.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-syncset.png")
print("GPM-TEST-OK")
