# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-28 フィルターを選ぶと Python のコードが出る）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import filtercode, gimp_io
PROC = "plug-in-gpm-filtercode"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
DST = OUT / "filtercode_out"
DST.mkdir()
def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, r.index(1)
    return r.index(0), list(r.index(1)), r.index(2), r.index(3)
def red(d, x, y=100):
    return round(d.get_pixel(x, y).get_rgba()[0], 3)
def copy_layer():
    dup = img.duplicate()
    return dup, dup.get_layers()[0]
img = Gimp.Image.new(300, 200, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "白", 0, 0, 300, 200, "#FFFFFF")
gimp_io.add_rect_layer(img, None, "黒", 0, 0, 150, 200, "#000000")
img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
layer = img.get_layers()[0]
BLUR_VALUES = [("std-dev-x", "double", 5.0), ("std-dev-y", "double", 5.0)]
before = [red(layer, x) for x in (140, 145, 150, 155, 160)]

print("1回目：ぼかし（gegl:gaussian-blur）のコードを出す（最初の値のまま）")
st, lines, code, fname = run()
for t in lines:
    print("   ", t)
check(st == OK and fname == "", "コードを出した。ファイルは書いていない")
check(filtercode.verify(code, "gegl:gaussian-blur", BLUR_VALUES) == [], "作ったコードは、決まった形の行だけ")
check([red(layer, x) for x in (140, 145, 150, 155, 160)] == before, "開いている画像は変えていない")

print("2回目：作ったコードを、テストの中で画像の複製に動かしてみる")
dup, drawable = copy_layer()
exec(code, {"Gimp": Gimp, "Gegl": Gegl, "drawable": drawable})
print("    境目のまわりの明るさ（前）：", before)
print("    境目のまわりの明るさ（後）：", [red(drawable, x) for x in (140, 145, 150, 155, 160)])
check(red(drawable, 145) > 0 and red(drawable, 155) < 1, "境目がぼけた")
dup.delete()

print("3回目（失敗1）：設定の文字を、そのままコードに埋めこむ")
evil = 'std-dev-x=5); __import__("os").system("echo pwned"'
naive = filtercode.render_naive("gegl:gaussian-blur", filtercode.parse_settings(evil))
print("    わざと書いた設定：", evil)
print("    埋めこんだ行：", naive.splitlines()[3])
compile(naive, "filter.py", "exec")
print("    読み直すと：", filtercode.verify(naive, "gegl:gaussian-blur", BLUR_VALUES)[0])
check(len(filtercode.verify(naive, "gegl:gaussian-blur", BLUR_VALUES)) == 1, "設定に書いたコードが、そのまま動くコードになった")
st, l, c, err = run(settings=evil)
check(st == ERR, f"このツールは、数でない値を断った（{err}）")
st, l, c, err = run(filter_name='gegl:gaussian-blur", "x"); import os; #')
check(st == ERR, f"フィルターの名前に書いたコードも断った（{err}）")

print("4回目（失敗2）：値を文字のまま設定する")
dup, drawable = copy_layer()
f = Gimp.DrawableFilter.new(drawable, "gegl:gaussian-blur", "test")
cfg = f.get_config()
cfg.set_property("clip-extent", "false")
print("    clip-extent に \"false\" を入れると：", cfg.get_property("clip-extent"))
try:
    cfg.set_property("std-dev-x", "3")
    msg = "入った"
except TypeError as e:
    msg = f"{type(e).__name__}（{str(e).split(' when ')[0]}）"
print("    std-dev-x に \"3\" を入れると：", msg)
check(cfg.get_property("clip-extent") is True and msg.startswith("TypeError"), "文字の \"false\" は「はい」になり、\"3\" はエラー")
dup.delete()
st, lines, code, fname = run(settings="std-dev-x=3, clip-extent=false")
print("   ", [l for l in lines if "clip-extent'" in l][0].strip())
check(st == OK and "config.set_property('clip-extent', False)" in code and "config.set_property('std-dev-x', 3.0)" in code,
      "設定の型に合わせて、False と 3.0 にした")

print("5回目（失敗3）：範囲の外の数と、知らない選択肢")
import warnings
dup, drawable = copy_layer()
f = Gimp.DrawableFilter.new(drawable, "gegl:gaussian-blur", "test")
cfg = f.get_config()
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    cfg.set_property("std-dev-x", 10.0)
    cfg.set_property("std-dev-x", 5000.0)
    cfg.set_property("filter", "bogus")
    print("    std-dev-x に 10、次に 5000 を入れると：", cfg.get_property("std-dev-x"))
    print("    filter に \"bogus\" を入れると：", cfg.get_property("filter"))
    got = []
    for v in (1500.1, 1501.0, -1.0, 1e20):
        cfg.set_property("std-dev-x", v)
        got.append(cfg.get_property("std-dev-x"))
    print("    続けて 1500.1・1501・-1・1e20 を入れると：", got)
    cfg.set_property("std-dev-x", 1500.0)
    cfg.set_property("std-dev-x", 1500.1)
    at_max = cfg.get_property("std-dev-x")
    print("    1500 を入れてから 1500.1 を入れると：", at_max)
print("    出た警告（例外ではない）：", len(caught), "件。1 件目：", str(caught[0].message) if caught else "なし")
check(cfg.get_property("filter") == "auto" and got == [10.0] * 4 and at_max == 1500.0 and len(caught) == 7,
      "例外にならず、前の値のまま。警告の文が出るだけ")
dup.delete()
st, l, c, err = run(settings="std-dev-x=5000")
check(st == ERR, f"このツールは、範囲の外の数を断った（{err}）")
st, l, c, err = run(settings="filter=bogus")
check(st == ERR, f"このツールは、知らない選択肢を断った（{err}）")

print("6回目：あとから直せる形（append_filter）と、色の設定")
st, lines, code, fname = run(apply_mode="append")
dup, drawable = copy_layer()
exec(code, {"Gimp": Gimp, "Gegl": Gegl, "drawable": drawable})
check(code.endswith("drawable.append_filter(drawable_filter)\n") and len(drawable.get_filters()) == 1,
      "append_filter では、レイヤーにフィルターが 1 つついた")
check(red(drawable, 145) == 0.0, "append_filter では、レイヤーの画素はそのまま（あとから外せる）")
dup.delete()
st, lines, code, fname = run(filter_name="gegl:color-overlay", settings="value=#336699")
print("   ", [l for l in lines if "Gegl.Color" in l][0].strip())
dup, drawable = copy_layer()
exec(code, {"Gimp": Gimp, "Gegl": Gegl, "drawable": drawable})
rgba = drawable.get_pixel(200, 100).get_rgba()
print("    白いところの色（0〜1）：", tuple(round(v, 3) for v in rgba[:3]))
check(st == OK and abs(rgba[2] - 0.319) < 0.01, "色は Gegl.Color.new で入れ、青みがかった色になった")
dup.delete()

print("7回目：コードをファイルに書く")
st, lines, code, fname = run(output_folder=DST)
st2, l2, code2, fname2 = run(output_folder=DST)
print("   ", lines[-1], "／", l2[-1])
check(fname == "gaussian-blur-filter.py" and fname2 == "gaussian-blur-filter (2).py", "2 回目は「 (2)」。上書きしない")
check((DST / fname).read_text(encoding="utf-8") == code, "書いたファイルの中身は、作ったコードと同じ")

print("8回目：断るもの")
before_files = sorted(p.name for p in DST.iterdir())
st, l, c, err = run(filter_name="gegl:gaussian_blur")
check(st == ERR and "gegl:gaussian-blur" in err, f"名前のまちがいは、近い名前を勧めた（{err}）")
st, l, c, err = run(settings="std-dev=5")
check(st == ERR and "std-dev-x" in err, f"ない設定の名前は、近い名前を勧めた（{err}）")
st, l, c, err = run(settings="std-dev-x=5, std-dev-x=6")
check(st == ERR, f"同じ設定の 2 回書きは断った（{err}）")
st, l, c, err = run(settings="std-dev-x=" + "9" * 200)
check(st == ERR, f"長すぎる値は断った（{err}）")
st, l, c, err = run(filter_name="gegl:pixelize", settings="background=red")
check(st == ERR, f"色は #RRGGBB だけ（{err}）")
st, l, code1, f1 = run()
tampered = {"True": code1.replace("5.0", "True", 1), "1e400": code1.replace("5.0", "1e400", 1),
            "つなげた文字": code1.replace("'gegl:gaussian-blur'", "'gegl:gaussian' '-blur'")}
bad = [k for k, src in tampered.items() if filtercode.verify(src, "gegl:gaussian-blur", BLUR_VALUES)]
print("    手で書きかえたコードを読み直すと、断ったもの：", "・".join(bad))
check(bad == list(tampered), "手で書きかえた True・1e400・つなげた文字は、決まった形と認めない")
try:
    filtercode.verify(code1, "gegl:gaussian-blur", None)
    no_values = "通った"
except TypeError as e:
    no_values = str(e)
check(no_values == "verify には、フィルターの名前と入れた値が要ります", f"入れた値なしでは確かめない（{no_values}）")
link = OUT / "filtercode_link"
os.symlink(DST, link)
st, l, c, err = run(output_folder=link)
check(st == ERR, f"リンクのフォルダには書かない（{err}）")
check(sorted(p.name for p in DST.iterdir()) == before_files, "断ったときは、何も書いていない")
check([red(layer, x) for x in (140, 145, 150, 155, 160)] == before, "開いている画像は最後まで変えていない")
print("GPM-TEST-OK")
