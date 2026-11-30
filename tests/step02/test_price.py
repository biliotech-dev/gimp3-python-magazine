# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-23 チラシの価格表示）
import os, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, price

PROC = "plug-in-gpm-price"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "price_png"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None, r.index(1)
    return r.index(0), r.index(1), list(r.index(2)), r.index(3)


def canvas(w, h, color="#FFF8E1"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "背景", 0, 0, w, h, color)
    return img


def ink(img, layer):
    """レイヤーの、色のついたところの (x, y, w, h)。複製で測る。"""
    i = [l for l, _ in gimp_io.walk_all_layers(img)].index(layer)
    dup = img.duplicate()
    try:
        return gimp_io.content_bounds(dup, gimp_io.walk_all_layers(dup)[i][0])
    finally:
        dup.delete()


def text(img, s, x, y, size):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name("Noto Sans CJK JP Bold"), float(size), Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#D32F2F"))
    t.set_offsets(x, y)
    return t


def keep(img, name):
    d = img.duplicate()
    d.flatten()
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def show(lines):
    for t in lines:
        print("   ", t)


def digest(img):
    return [(l.get_name(), l.get_visible(), l.get_offsets()[1:]) for l, _ in gimp_io.walk_all_layers(img)]


print("1回目：税抜 1,800円 を、税率 10%・切り捨てで「1,980円（税込）」にする")
flyer = canvas(900, 300)
st, layer, lines, total = run(flyer, x=40, y=60)
show(lines)
check(st == OK and total == 1980 and lines[0].startswith("価格表示：1,980円（税込）"), "税込 1,980円")
check(lines[-1] == price.DISCLAIMER, "最後に、最新の案内で確かめるよう書いた")
check(layer.is_text_layer() and len(flyer.get_layers()) == 2, "テキストレイヤーを 1 つだけ足した")
box = ink(flyer, layer)
print("    文字の大きさ（色のついたところ）：", box[2], "x", box[3], "px")


print("    メニュー：", list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths()))
check("<Image>/Layer/GPM" in Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths(), "メニューは「レイヤー」→「GPM」（新しいレイヤーを足すツール）")

print("2回目（失敗1）：小数で 1.1 を掛けると、切り上げで 1 円ずれる。round() は 0.5 を偶数にする")
for base, how in ((100, "ceil"), (15, "round"), (225, "ceil")):
    rate = 8 if base == 225 else 10
    print(f"    税抜 {base}円・{rate}%・{price.ROUNDING_NAMES[how]}：小数で {base * (1 + rate / 100)!r} → "
          f"{price.with_tax_naive(base, rate, how)}円／整数で {price.with_tax(base, rate, how)}円")
check(price.with_tax_naive(100, 10, "ceil") == 111 and price.with_tax(100, 10, "ceil") == 110, "100円の切り上げは 110円（小数だと 111円）")
check(price.with_tax_naive(15, 10, "round") == 16 and price.with_tax(15, 10, "round") == 17, "16.5円の四捨五入は 17円（round() だと 16円）")
st, layer, lines, total = run(flyer, price=100, rounding="ceil", x=40, y=180)
check(st == OK and total == 110, "ツールでも 100円の切り上げは 110円")

print("3回目（失敗2）：税込 1,000円 から税抜を出して、もう一度税込にすると 999円")
st, layer, lines, total = run(flyer, price=1000, entered="total", style="nuki", x=400, y=180)
show(lines[:3])
check(st == OK and total == 1000 and "1,000円（税抜価格909円）" in lines[0], "税込で入れた 1,000円は変えない")
check(any("もう一度税込にすると 999円" in t for t in lines), "税抜 909円は目安で、戻すと 999円になると知らせた")

print("4回目（失敗3）：数字と「円」を別のレイヤーにして、上をそろえて置く")
sep = canvas(900, 300)
num = text(sep, "1,980", 40, 60, 120)
en = text(sep, "円", 40 + num.get_width(), 60, 60)
a, b = ink(sep, num), ink(sep, en)
print(f"    数字の下 {a[1] + a[3]}px／「円」の下 {b[1] + b[3]}px（{a[1] + a[3] - (b[1] + b[3])}px 上に浮いた）")
check(a[1] + a[3] - (b[1] + b[3]) > 30, "上をそろえると、「円」が 30px 以上浮く")
keep(sep, "step02-price-separate.png")
big = canvas(2600, 900)
raw = text(big, "0", 40, 0, 120)
raw.set_markup(f'<markup><span size="{120 * 1024}">1,980</span></markup>')     # 120 を 1024 倍しただけ
print("    画像の解像度：", [round(v) for v in big.get_resolution()[1:]], "dpi")
r = ink(big, raw)
print(f"    size=\"{120 * 1024}\" の数字の高さ {r[3]}px／120px のテキストレイヤーの数字の高さ {a[3]}px")
check(r[3] > a[3] * 3, "マークアップの size をそのまま 120×1024 にすると、数字が 3 倍より大きくなる")
big.delete()
one = canvas(900, 300)
st, layer, lines, total = run(one, x=40, y=60)
digits = text(one, "0", 40, 60, 120)
digits.set_markup('<markup>' + price._span("1,980", 120, 300.0) + '</markup>')
c, d = ink(one, layer), ink(one, digits)
print(f"    解像度で直して 1 つにすると：数字の高さ {d[3]}px／全体の下 {c[1] + c[3]}px／数字だけの下 {d[1] + d[3]}px")
check(abs(d[3] - a[3]) <= 1, "解像度で直すと、数字の高さは 120px のテキストレイヤーと同じ（差 1px 以内）")
check(abs((c[1] + c[3]) - (d[1] + d[3])) <= 8, "1 つのレイヤーにすると、「円」は数字の下にそろう（差 8px 以内）")
one.remove_layer(digits)
keep(one, "step02-price-one.png")

print("5回目：ほかの型・前につける文字・税抜を大きく出す型の注意")
mix = canvas(1200, 520)
st, l1, lines1, t1 = run(mix, price=10000, style="uchi", x=40, y=40)
st, l2, lines2, t2 = run(mix, price=10000, style="nuki-main", x=40, y=200)
st, l3, lines3, t3 = run(mix, price=1800, label="A&B <sale>", x=40, y=360)
show([lines1[0], lines2[0]] + [t for t in lines2 if "強調" in t or "0.5 倍" in t] + [lines3[0]])
check(lines1[0].startswith("価格表示：11,000円（うち消費税額等1,000円）"), "うち消費税額等の型")
check(lines2[0].startswith("価格表示：10,000円（税込価格11,000円）") and any("ことさら強調" in t for t in lines2)
      and any("0.5 倍以上" in t for t in lines2), "税抜を大きく出す型では、強調しすぎないよう知らせた")
mk = l3.get_markup()
check("A&amp;B &lt;sale&gt;" in mk and "<sale>" not in mk, "前につける文字の「<」「&」は、書式にならず、そのまま文字になる")
keep(mix, "step02-price-styles.png")

print("6回目：断るもの")
n = len(flyer.get_layers())
before = digest(flyer)
st, l, ln, err = run(flyer, label="x" * 21)
check(st == ERR, f"長すぎる前の文字は断った（{err}）")
st, l, ln, err = run(flyer, color="red")
check(st == ERR, f"#RRGGBB でない色は断った（{err}）")
check(len(flyer.get_layers()) == n and digest(flyer) == before, "断ったときは、レイヤーを足していない")
st, l, ln, total = run(flyer, price=0)
check(st == OK and total == 0, "0円も表示できる")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
