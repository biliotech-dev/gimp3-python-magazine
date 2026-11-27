# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-21 小さすぎる文字・細すぎる線の警告）
import os, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, legible

PROC = "plug-in-gpm-legible"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "legible_png"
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
    return r.index(0), r.index(1), list(r.index(2)), None


def canvas(w, h, color="#FFFFFF"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "背景", 0, 0, w, h, color)
    return img


def text(img, s, x, y, size, font="Noto Sans CJK JP Regular", unit=None, color="#000000"):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name(font), float(size), unit or Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def bar(img, name, x, y, w, h, angle=0.0):
    """黒い四角（線）のレイヤー。angle（度）だけ回す。"""
    layer = gimp_io.add_rect_layer(img, None, name, x, y, w, h, "#000000")
    if angle:
        layer = layer.transform_rotate(angle * 3.141592653589793 / 180, True, 0, 0)
    return layer


def keep(img, name, width=None):
    d = img.duplicate()
    d.flatten()
    if width and d.get_width() > width:
        d.scale(width, round(d.get_height() * width / d.get_width()))
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def find(lines, name):
    return next(t for t in lines if f"「{name}」" in t)


def show(lines):
    for t in lines:
        print("   ", t)


def digest(img):
    return [(l.get_name(), l.get_visible(), l.get_offsets()[1:]) for l, _ in gimp_io.walk_all_layers(img)]


print("1回目（失敗1）：SNS の画像（1080px）の 24px の文字を、スマホの幅 375px で見る")
sns = canvas(1080, 1080)
text(sns, "New menu", 60, 80, 120)
text(sns, "Weekdays 11:00-15:00", 60, 900, 24)
before = digest(sns)
st, prev, lines, err = run(sns, show_width=0)
show([find(lines, "Weekdays 11:00-15:00")])
check(st == OK and "○ 大丈夫" in find(lines, "Weekdays 11:00-15:00"), "等倍なら 24px で大丈夫")
prev.delete()
st, prev, lines, err = run(sns)
show(lines)
w = find(lines, "Weekdays 11:00-15:00")
check(st == OK and "× 注意" in w and "文字 8.3px（11px 未満）" in w, "375px の幅では 8.3px で、注意")
check("○ 大丈夫" in find(lines, "New menu"), "120px の見出しは 41.7px で大丈夫")
check("画像の中で 32px 以上" in lines[-2] and lines[-1] == legible.DISCLAIMER,
      "画像の中で何 px にすればよいかと、「目安です」を書いた")
check("全面のレイヤー（背景）" in lines[-3], "背景のレイヤーは調べないと書いた")
keep(prev, "step02-legible-sns.png", 540)
prev.delete()

print("2回目（失敗2）：同じ 2px の線を、横と斜め 45 度に置く（1080px の画像を 375px で見る）")
lines_img = canvas(1080, 640)
bar(lines_img, "横の線", 60, 40, 700, 2)
bar(lines_img, "斜めの線", 300, 340, 500, 2, 45.0)
st, prev, lines, err = run(lines_img)
show(lines[1:3])
h, d = find(lines, "横の線"), find(lines, "斜めの線")
check(st == OK and "× 注意" in h and "（細い）" in h, "横の 2px の線は、画面で 0.69px で細い")
check("× 注意" in d and "（細い）" in d, "斜めの線も細い（斜めの向きも数えた）")
layer = next(l for l, _ in gimp_io.walk_all_layers(lines_img) if l.get_name() == "斜めの線")
dup = lines_img.duplicate()
box = gimp_io.content_bounds(dup, next(l for l, _ in gimp_io.walk_all_layers(dup) if l.get_name() == "斜めの線"))
dup.delete()
ox, oy = layer.get_offsets()[1:]
data = bytes(layer.get_buffer().get(Gegl.Rectangle.new(box[0] - ox, box[1] - oy, box[2], box[3]), 1.0,
                                    "R'G'B'A u8", Gegl.AbyssPolicy.NONE))[3::4]
k = legible.scale(1080, 375)
hv = legible.widths(data, box[2], box[3], diagonal=False)
dg = legible.widths(data, box[2], box[3])
print(f"    横と縦だけ：画像で {legible.median(hv):.2f}px → 画面で {legible.median(hv) * k:.2f}px")
print(f"    斜めも数える：画像で {legible.median(dg):.2f}px → 画面で {legible.median(dg) * k:.2f}px")
check(legible.median(dg) * k < legible.MIN_LINE_PX <= legible.median(hv) * k,
      "横と縦だけで数えると、斜めの線は太く出て、見のがしていた")
keep(prev, "step02-legible-lines.png", 540)
prev.delete()

print("3回目（失敗3）：大きさは足りているのに、細いフォントで線が 1px を切る")
thin = canvas(1080, 600)
text(thin, "Regular 40px", 60, 80, 40, "IBM Plex Sans Regular")
text(thin, "Thin 40px", 60, 300, 40, "IBM Plex Sans Thin")
st, prev, lines, err = run(thin)
r, t = find(lines, "Regular 40px"), find(lines, "Thin 40px")
show([r, t])
check(st == OK and "○ 大丈夫" in r and "文字 13.9px" in r, "ふつうの太さの 40px は、13.9px で、線もぎりぎり足りて大丈夫")
check("× 注意" in t and "文字 13.9px・" in t and "（細い）" in t and "11px 未満" not in t,
      "Thin の 40px は、大きさは足りても、線が細いと知らせた")
keep(prev, "step02-legible-thin.png", 540)
prev.delete()

print("4回目：pt の大きさ・グループの中・見えないレイヤー")
mix = canvas(600, 300)
mix.set_resolution(72.0, 72.0)
text(mix, "10pt at 72dpi", 20, 20, 10, unit=Gimp.Unit.point())
group = Gimp.GroupLayer.new(mix, "グループ")
mix.insert_layer(group, None, 0)
inner = Gimp.TextLayer.new(mix, "In group", Gimp.Font.get_by_name("Noto Sans CJK JP Regular"), 30.0, Gimp.Unit.pixel())
mix.insert_layer(inner, group, 0)
inner.set_offsets(20, 100)
hidden = text(mix, "Hidden 8px", 20, 200, 8)
hidden.set_visible(False)
st, prev, lines, err = run(mix, show_width=0)
show(lines[:4])
check(st == OK and "文字 10.0px（11px 未満）" in find(lines, "10pt at 72dpi"), "72dpi の 10pt は 10px で、注意")
check("○ 大丈夫" in find(lines, "In group"), "グループの中の文字も調べた")
check(not any("Hidden 8px" in t for t in lines), "見えないレイヤーは調べない")
prev.delete()

print("5回目：断るもの")
empty = canvas(300, 200)
n_images = len(Gimp.get_images())
st, p, l, err = run(empty)
check(st == ERR, f"背景しかなければ断った（{err}）")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(digest(sns) == before and len(sns.get_layers()) == 3, "元の画像は変わっていない（レイヤーの数・見え方・位置）")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
