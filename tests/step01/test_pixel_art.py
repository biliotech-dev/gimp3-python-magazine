# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-16 ピクセルアートの整数倍拡大）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io

PROC = "plug-in-gpm-pixel-art"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("pixel-art", ["step01/photo_gps.jpg"])


def make_sprite(path):
    """16x16 の透明な絵に、5x5 の四角を4色（赤・緑・青・黄）。"""
    img = Gimp.Image.new(16, 16, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "絵", 16, 16, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.TRANSPARENT)
    Gimp.context_push()
    for x, y, c in [(2, 2, "#E04040"), (8, 2, "#40A040"), (2, 8, "#4040E0"), (8, 8, "#F0D000")]:
        img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, 5, 5)
        Gimp.context_set_foreground(Gegl.Color.new(c))
        layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)
    gimp_io.export_image(img, path, "png")
    img.delete()


def stripes(path):
    """16x4 の、1px ごとの黒白のしま。"""
    img = Gimp.Image.new(16, 4, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "しま", 16, 4, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.WHITE)
    for x in range(0, 16, 2):
        img.select_rectangle(Gimp.ChannelOps.ADD, x, 0, 1, 4)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new("#000000"))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    Gimp.Selection.none(img)
    gimp_io.export_image(img, path, "png")
    img.delete()


def pixels(img):
    w, h = img.get_width(), img.get_height()
    flat = img.duplicate()
    flat.convert_rgb() if flat.get_base_type() != Gimp.ImageBaseType.RGB else None
    flat.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    d = flat.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8",
                                             Gegl.AbyssPolicy.NONE)
    flat.delete()
    return [bytes(d[i:i + 4]) for i in range(0, len(d), 4)]


def n_colors(img):
    return len(set(pixels(img)))


def runs(row):
    out, prev = [], None
    for p in row:
        if p == prev:
            out[-1] += 1
        else:
            out.append(1)
            prev = p
    return out


def run_get(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


def temp_palettes():
    return [p.get_name() for p in Gimp.palettes_get_list("gpm-pixel-art")]


make_sprite(src / "sprite.png")
stripes(src / "stripes.png")
sprite = load(src / "sprite.png")
base = n_colors(sprite)

print("比べるため：GIMP の拡大を、そのまま使う（プラグインを使わない）")
for label, interp in (("最初の補間（キュービック）", None), ("補間なし（NONE）", Gimp.InterpolationType.NONE)):
    dup = sprite.duplicate()
    Gimp.context_push()
    if interp is not None:
        Gimp.context_set_interpolation(interp)
    dup.scale(128, 128)
    Gimp.context_pop()
    print(f"    {label}：16x16 の {base} 色 → 128x128 で {n_colors(dup)} 色")
    dup.delete()
st_img = load(src / "stripes.png")
dup = st_img.duplicate()
Gimp.context_push()
Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
dup.scale(24, 6)
Gimp.context_pop()
print("    1px のしまを 1.5 倍（補間なし）：しまの幅", runs(pixels(dup)[:24]))
dup.delete()

print("0回目：4倍（最初の値）")
st, img = run_get(sprite)
print(f"    画像: {img.get_width()} x {img.get_height()}／色の数 {n_colors(img)}（元 {base}）")
check(st == OK and (img.get_width(), img.get_height()) == (64, 64), "16x16 が 64x64 になった")
check(n_colors(img) == base, "色の数が増えていない（にじんでいない）")
check(img.get_layers()[0].get_name() == "ドット絵 ×4", "レイヤーの名前に倍率")
img.delete()
st, img = run_get(st_img, scale=3)
print("    しまを 3 倍：しまの幅", runs(pixels(img)[:48]))
check(set(runs(pixels(img)[:48])) == {3}, "しまの幅が、どこも 3px（整数倍だとそろう）")
img.delete()

print("1回目：長い辺の上限 100px")
st, img = run_get(sprite, scale=16, fit_long_edge=100)
print(f"    画像: {img.get_width()} x {img.get_height()}")
check(st == OK and img.get_width() == 96, "100 を超えない、いちばん大きい整数倍（6倍・96px）")
img.delete()

print("2回目：色の数を 3 に（ディザなし）")
st, img = run_get(sprite, colors_mode="count", max_colors=3)
cols = {p for p in pixels(img) if p[3] == 255}
print(f"    画像の種類: {img.get_base_type().value_nick}／不透明な色 {len(cols)}")
check(st == OK and img.get_base_type() == Gimp.ImageBaseType.INDEXED and len(cols) <= 3, "インデックスの画像で、3色以下")
img.delete()

print("3回目：パレット（.gpl）の色だけに")
gpl = src / "four.gpl"
gpl.write_text("GIMP Palette\nName: four\n#\n  0   0   0 黒\n255 255 255 白\n224  64  64 赤\n 64 160  64 緑\n",
               encoding="utf-8")
st, img = run_get(sprite, colors_mode="palette", palette_file=gpl, output_folder=dst)
allowed = {bytes([0, 0, 0, 255]), bytes([255, 255, 255, 255]), bytes([224, 64, 64, 255]), bytes([64, 160, 64, 255])}
cols = {p for p in pixels(img) if p[3] == 255}
print(f"    使われた色: {sorted(c.hex() for c in cols)}")
check(st == OK and cols <= allowed, "パレットにある色だけになった")
check(temp_palettes() == [], "一時的なパレットは消えている（パレットの一覧に残らない）")
out = dst / "sprite_x4.png"
check(out.exists() and b"eXIf" not in out.read_bytes() and b"tEXt" not in out.read_bytes(),
      "sprite_x4.png を、EXIF・文字の情報なしで書き出した")
img.delete()
st, img = run_get(sprite, colors_mode="palette", palette_file=gpl, output_folder=dst)
check((dst / "sprite_x4 (2).png").exists(), "上書きせず「(2)」をつけた")

print("比べるため：できた絵を JPEG（品質 90）で保存して開き直す")
jpg = OUT / "pixel-art" / "check.jpg"
flat = img.duplicate()
flat.convert_rgb()
flat.flatten()
gimp_io.export_image(flat, jpg, "jpeg", quality=90)
flat.delete()
back = load(jpg)
print(f"    PNG の色 {n_colors(img)} → JPEG を開き直すと {n_colors(back)} 色")
check(n_colors(back) > n_colors(img), "JPEG にすると、色が増える（にじむ）。プラグインは PNG だけを書き出す")
back.delete()
img.delete()

print("断る場面")
bad = OUT / "pixel-art" / "bad"
bad.mkdir()
(src / "not.gpl").write_text("JASC-PAL\n0100\n2\n0 0 0\n255 255 255\n", encoding="utf-8")
(src / "big.gpl").write_text("GIMP Palette\n" + "".join(f"{i % 256} {i // 256} 0\n" for i in range(300)), encoding="utf-8")
(src / "over.gpl").write_text("GIMP Palette\n0 0 0\n300 0 0\n", encoding="utf-8")
(src / "link.gpl").symlink_to(gpl)
photo = load(src / "photo_gps.jpg")
n_before = len(Gimp.get_images())
for image, props, why in [(sprite, dict(colors_mode="palette", palette_file=src / "not.gpl"), "GIMP のパレットでないファイル"),
                          (sprite, dict(colors_mode="palette", palette_file=src / "big.gpl"), "300色のパレット"),
                          (sprite, dict(colors_mode="palette", palette_file=src / "over.gpl"), "0〜255 の外の数字"),
                          (sprite, dict(colors_mode="palette", palette_file=src / "link.gpl"), "リンクのパレット"),
                          (sprite, dict(colors_mode="palette"), "パレットを選んでいない指定"),
                          (photo, dict(), "大きすぎる元の絵（1200x800 の写真）")]:
    p = dict(output_folder=bad)
    p.update(props)
    check(run_get(image, **p)[0] != OK, f"{why}は断った")
check(list(bad.iterdir()) == [] and len(Gimp.get_images()) == n_before, "断ったときは、何も書かず、画像も残さない")
check(temp_palettes() == [], "断ったあとも、一時的なパレットは残っていない")
check(n_colors(sprite) == base and sprite.get_width() == 16, "開いている画像は変わっていない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
