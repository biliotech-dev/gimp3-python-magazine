# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-19 文字のコントラスト比チェック）
import csv, os, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import contrast, gimp_io

PROC = "plug-in-gpm-contrast"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "contrast_png"
PNG.mkdir()


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(1)] + [list(r.index(i)) for i in range(2, 5)], None


def canvas(w, h, color="#FFFFFF"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "背景", 0, 0, w, h, color)
    return img


def gradient(img, left, right):
    """背景のレイヤーを、左から右へのグラデーションにする（画素を直接書く）。"""
    layer = img.get_layers()[-1]
    w, h = img.get_width(), img.get_height()
    row = b"".join(bytes(round(left[k] + (right[k] - left[k]) * x / (w - 1)) for k in range(3)) + b"\xff"
                   for x in range(w))
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", row * h)
    buf.flush()
    layer.update(0, 0, w, h)


def text(img, s, x, y, size, color, font="Sans-serif", unit=None):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), float(size), unit or Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def keep(img, name, width=None):
    d = img.duplicate()
    d.flatten()
    if width and d.get_width() > width:
        d.scale(width, round(d.get_height() * width / d.get_width()))
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def find(lines, name):
    """結果の文から、その文字の行を探す（上のレイヤーから順に並ぶ）。"""
    return next(t for t in lines if f"「{name}」" in t)


def show(lines):
    for t in lines:
        print("   ", t)


def digest(img):
    return [(l.get_name(), l.get_visible(), l.get_offsets()[1:]) for l, _ in gimp_io.walk_all_layers(img)]


print("1回目：白い紙に、黒の見出しと灰色の文字 3 つ（AA・等倍）")
poster = canvas(800, 420)
text(poster, "Sale 50% OFF", 40, 30, 56, "#000000")
text(poster, "Open 10:00-19:00", 40, 130, 20, "#767676")
text(poster, "Last order 18:30", 40, 190, 20, "#777777")
text(poster, "Parking available", 40, 250, 20, "#959595")
before = digest(poster)
st, (prev, lines, notes, saved), err = run(poster)
show(lines)
check(st == OK and "合格 2・不足 2・要確認 0" in lines[0], "合格 2・不足 2")
check(lines[-1] == contrast.DISCLAIMER, "最後に「読みやすさの保証ではない」と書いた")
keep(prev, "step02-contrast-poster.png")
prev.delete()

print("2回目（失敗1）：4.478:1 を小数第 1 位に丸めると 4.5 に見える")
r = contrast.ratio((0x77, 0x77, 0x77), (255, 255, 255))
print(f"    #777777 と白：そのまま {r}／round(r, 1) は {round(r, 1)}／このツールの表示は {contrast.shown(r)}")
check(round(r, 1) == 4.5 and contrast.shown(r) == "4.47" and r < 4.5, "丸めると 4.5、切り捨てなら 4.47（不足）")

print("3回目（失敗2）：グラデーションの上の白い文字")
grad = canvas(800, 300)
gradient(grad, (16, 40, 80), (170, 205, 240))
text(grad, "Summer Festival", 60, 110, 64, "#FFFFFF")
st, (prev, lines, notes, saved), err = run(grad)
show([find(lines, "Summer Festival")] + notes)
check(st == OK and "× 不足" in find(lines, "Summer Festival") and len(notes) == 1 and "背景の平均の色となら" in notes[0],
      "平均の色では合格でも、明るいところで不足と知らせた")
keep(prev, "step02-contrast-gradient.png")
prev.delete()
spot = canvas(800, 300, "#1A2A4A")
gimp_io.add_rect_layer(spot, None, "明るい点", 300, 140, 12, 12, "#F0F0F0")   # 文字の下に、小さな明るい点
text(spot, "Summer Festival", 60, 110, 64, "#FFFFFF")
st, (prev, lines, notes, saved), err = run(spot)
prev.delete()
show([find(lines, "Summer Festival")])
check("× 不足" in find(lines, "Summer Festival") and "（参考：悪いほうの 1% を除くと" in find(lines, "Summer Festival"),
      "小さな明るい点だけでも、いちばん悪い値で不足。1% を除いた値は参考に並べた")

print("4回目（失敗3）：SNS の画像（1080px）を、スマホで 375px の幅で見る")
sns = canvas(1080, 1080)
text(sns, "New menu", 60, 80, 120, "#000000")
text(sns, "Weekdays 11:00-15:00", 60, 400, 30, "#949494")
st, (prev, lines, notes, saved), err = run(sns)
w = find(lines, "Weekdays 11:00-15:00")
show([w])
check(st == OK and "○ 合格" in w and "大きい文字" in w, "等倍なら 30px は大きい文字で、3:1 で合格")
prev.delete()
st, (prev, lines, notes, saved), err = run(sns, show_width=375)
w = find(lines, "Weekdays 11:00-15:00")
show([w])
check(st == OK and "× 不足" in w and "ふつうの文字" in w and "10.4px" in w,
      "375px の幅で見ると 10.4px のふつうの文字で、不足")
keep(prev, "step02-contrast-sns.png", 540)
prev.delete()

print("5回目：太字・pt の大きさ・不透明度・AAA")
mix = canvas(800, 360)
mix.set_resolution(72.0, 72.0)
text(mix, "Bold 20px", 40, 30, 20, "#949494", "Sans-serif Bold")
text(mix, "Regular 20px", 40, 90, 20, "#949494")
text(mix, "18pt at 72dpi", 40, 150, 18, "#949494", unit=Gimp.Unit.point())
faint = text(mix, "Half opacity", 40, 210, 40, "#000000")
faint.set_opacity(60.0)
st, (prev, lines, notes, saved), err = run(mix)
b, g, pt, h = (find(lines, n) for n in ("Bold 20px", "Regular 20px", "18pt at 72dpi", "Half opacity"))
show([b, g, pt, h])
check("○ 合格" in b and "太字" in b, "太字の 20px は大きい文字（14pt＝18.67px 以上）で合格")
check("× 不足" in g, "ふつうの太さの 20px は不足")
check("× 不足" in pt and "18.0px" in pt and "ふつうの文字" in pt,
      "72dpi の画像の 18pt は 18px。画面の 18pt（24px）より小さいので、ふつうの文字として不足")
check("△ 要確認" in h and "不透明度 60%" in h, "不透明度 60% の文字は判定せず、要確認にした")
prev.delete()
st, (prev, lines, notes, saved), err = run(poster, level="AAA")
show(lines[:1])
check(st == OK and "合格 1・不足 3" in lines[0], "AAA（7:1）では、黒の見出しだけ合格")
prev.delete()

print("6回目：CSV に書き出す（数式に見える文字は無効に・上書きしない）")
formula = canvas(600, 200)
text(formula, "=HYPERLINK(1)", 20, 40, 40, "#000000")
out = OUT / "contrast_out"
out.mkdir()
st, (prev, lines, notes, saved), err = run(formula, output_folder=out)
prev.delete()
st, (prev, lines, notes, saved2), err = run(formula, output_folder=out)
prev.delete()
print("    書き出し：", saved, saved2)
rows = read_report(out / saved[0])
print("    CSV の 2 行目：", rows[1][:3], rows[1][9])
check(saved == ["image-contrast.csv"] and saved2 == ["image-contrast (2).csv"], "2 回目は「 (2)」をつけた")
check(rows[1][0] == "'=HYPERLINK(1)" and rows[1][9] == "合格", "「=」で始まる文字は「'」をつけて、数式にしない")

print("7回目：断るもの")
empty = canvas(300, 200)
n_images = len(Gimp.get_images())
st, r, err = run(empty)
check(st == ERR, f"文字のレイヤーがなければ断った（{err}）")
link = OUT / "contrast_link"
link.symlink_to(out)
st, r, err = run(poster, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(sorted(x.name for x in out.iterdir()) == ["image-contrast (2).csv", "image-contrast.csv"], "断ったときは、何も書いていない")
check(digest(poster) == before and len(poster.get_layers()) == 5, "元の画像は変わっていない（レイヤーの数・見え方・位置）")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
