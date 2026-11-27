# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-24 ひな形）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl

PROC = "plug-in-gpm-template"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("template")


def run_get(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def guides(img):
    xs, ys = [], []
    g = img.find_next_guide(0)
    while g:
        (xs if img.get_guide_orientation(g) == Gimp.OrientationType.VERTICAL else ys).append(img.get_guide_position(g))
        g = img.find_next_guide(g)
    return sorted(xs), sorted(ys)


def names(img):
    return [l.get_name() for l in img.get_layers()]


def seen(img, x, y):
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    b = m.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)
    d.delete()
    return list(b)[:3]


print("0回目：失敗の確認（GIMP に入っているテンプレート）")
tpl = os.path.join(Gimp.sysconf_directory(), "templaterc")          # GIMP に入っているテンプレートの一覧
text = open(tpl, encoding="utf-8").read()
def tsize(name):
    i = text.index('(GimpTemplate "' + name + '"')
    part = text[i:i + 200]
    w = int(part.split("(width ")[1].split(")")[0]); h = int(part.split("(height ")[1].split(")")[0])
    return w, h
b5, b5j, a4 = tsize("B5 (300 ppi)"), tsize("B5-Japan (300 ppi)"), tsize("A4 (300 ppi)")
print("    B5 (300 ppi):", b5, "／B5-Japan (300 ppi):", b5j, "／A4 (300 ppi):", a4)
check(b5 == (2079, 2953) and b5j == (2150, 3035), "GIMP の「B5」は ISO の B5（176×250mm）。日本の B5 は「B5-Japan」")
check(a4 == (2480, 3508) and "guide" not in text.lower(), "テンプレートの A4 は仕上がりと同じ大きさで、塗り足しもガイドもない")

print("1回目：チラシ B5（JIS）")
st, img = run_get(preset="flyer-b5", orientation="portrait", dpi=300, bleed_mm=3.0, safe_mm=5.0, background="#FFF5E0")
xs, ys = guides(img)
print("    大きさ", img.get_width(), img.get_height(), "／解像度", img.get_resolution()[1:], "／レイヤー", names(img))
print("    縦のガイド", xs, "／横のガイド", ys)
check(st == OK and (img.get_width(), img.get_height()) == (2220, 3105), "182×257mm に、まわり 3mm（35px）を足して 2220x3105")
check(names(img) == ["文字", "写真", "背景"] and img.get_layers()[0].is_group() and img.get_layers()[1].is_group(),
      "上から「文字」「写真」（グループ）、「背景」")
check(xs == [35, 94, 1110, 2126, 2185] and ys == [35, 94, 1552, 3011, 3070], "仕上がり・内側の余白・真ん中にガイドを引いた")
check(img.get_resolution()[1:] == (300.0, 300.0) and seen(img, 0, 0) == [255, 245, 224], "解像度は 300 dpi、背景は指定の色")
check(bytes(img.get_parasite("gpm-template").get_data()) == b"flyer-b5", "どのひな形から作ったかの印を残した")

print("2回目：XCF と PNG")
xcf = dst / "flyer.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(xcf)), None)
img2 = load(xcf)
check(guides(img2) == (xs, ys) and "gpm-template" in img2.get_parasite_list(), "XCF に保存して開き直しても、ガイドと印が残った")
png = dst / "flyer.png"
flat = img.duplicate()
flat.flatten()
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, flat, Gio.File.new_for_path(str(png)), None)
img3 = load(png)
print("    PNG を開き直したガイド:", guides(img3))
check(guides(img3) == ([], []), "PNG にはガイドが残らない（作業は XCF で続ける）")

print("3回目：SNS")
st, img = run_get(preset="sns-youtube-banner")
xs, ys = guides(img)
print("    大きさ", img.get_width(), img.get_height(), "／縦", xs, "／横", ys)
check(st == OK and (img.get_width(), img.get_height()) == (2048, 1152), "YouTube のバナーは 2048x1152")
check(xs == [407, 1024, 1642] and ys == [407, 576, 745], "文字とロゴの安全な範囲（1235x338）を、真ん中にガイドで示した")
st, img = run_get(preset="sns-note-site-header")
xs, ys = guides(img)
check(st == OK and (img.get_width(), img.get_height()) == (1920, 640) and xs == [320, 960, 1600],
      "note のヘッダーは 1920x640、スマートフォンで見える中央 1280px にガイド")

print("断る場面")
n_images = len(Gimp.get_images())
st, _ = run_get(preset="flyer-a4", background="white")
check(st != OK and len(Gimp.get_images()) == n_images, "色が #RRGGBB でなければ断った（画像も作らなかった）")
st, img = run_get(preset="flyer-a3", orientation="landscape", dpi=300, bleed_mm=0.0, safe_mm=0.0)
check(st == OK and (img.get_width(), img.get_height()) == (4961, 3508), "A3 横・塗り足しなしは 4961x3508（420×297mm）")
print("GPM-TEST-OK")
