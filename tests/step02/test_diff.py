# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-2 差分の強調・左右比較）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import diff, gimp_io

PROC = "plug-in-gpm-diff"
OK = Gimp.PDBStatusType.SUCCESS
W, H = 480, 320
src, dst = fresh_dirs("diff")


def fill_rect(img, layer, x, y, w, h, color):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)


def make_page(button="#1E64C8", bars=10, dot=False):
    """480x320 の、画面の写しに見立てた画像。灰色の帯、ボタン、黒い棒の「文字」の行。"""
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, "画面", W, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    layer.fill(Gimp.FillType.WHITE)
    Gimp.context_push()
    fill_rect(img, layer, 0, 0, W, 32, "#E0E0E0")
    fill_rect(img, layer, 300, 240, 140, 40, button)
    for i in range(bars):
        fill_rect(img, layer, 40 + i * 14, 100, 9, 16, "#333333")
    if dot:
        fill_rect(img, layer, 400, 150, 1, 1, "#000000")
    Gimp.context_pop()
    Gimp.Selection.none(img)
    return img


def px(drawable, x, y, w=1, h=1, fmt="R'G'B'A u8"):
    return bytes(drawable.get_buffer().get(Gegl.Rectangle.new(x, y, w, h), 1.0, fmt, Gegl.AbyssPolicy.NONE))


def run_get(after, before, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", after)
    cfg.set_property("before", before)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, None
    return r.index(0), r.index(1), r.index(2)


def layer_named(img, name):
    return [l for l in img.get_layers() if l.get_name() == name][0]


before = make_page()
after = make_page(button="#1E6AC8", bars=9, dot=True)   # ボタンの色を少し、文字の棒を1本減らす、点を1つ
n_images = len(Gimp.get_images())
b_px, a_px = px(before.get_layers()[0], 0, 0, W, H), px(after.get_layers()[0], 0, 0, W, H)

print("0回目：GIMP のレイヤーモード「差の絶対値」で重ねる（プラグインは使わない）")
work = before.duplicate()
top = Gimp.Layer.new_from_drawable(after.get_layers()[0], work)
work.insert_layer(top, None, 0)
top.set_mode(Gimp.LayerMode.DIFFERENCE)
merged = work.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
for name, (x, y) in [("ボタン（色を少し変えた）", (370, 260)), ("消した文字の棒", (170, 108)),
                     ("足した点", (400, 150)), ("変えていないところ", (20, 200))]:
    v = tuple(px(merged, x, y, fmt="R'G'B' u8"))
    print(f"    {name}：{v}")
check(tuple(px(merged, 370, 260, fmt="R'G'B' u8")) == (0, 6, 0),
      "差の絶対値では、ボタンの違いは (0, 6, 0)。ほとんど黒で、目では見つけにくい")
work.delete()

print("1回目：しきい値 16（最初の値）・後の画像に印")
st, res, count = run_get(after, before)
print(f"    違う画素：{count}")
names = [l.get_name() for l in res.get_layers()]
print("    レイヤー：", names)
check(st == OK and names == ["違いのあるところ（四角）", "違い（印）", "後（今の画像）"], "後の画像に、印と四角のレイヤーを重ねた")
marks = layer_named(res, "違い（印）")
check(px(marks, 170, 108)[3] == 255 and px(marks, 400, 150)[3] == 255, "消した文字の棒と、足した1つの点に印がついた")
check(px(marks, 404, 150)[3] == 255 and px(marks, 406, 150)[3] == 0, "1つの点の印は、4px 太らせた（4px 先まで）")
check(px(marks, 370, 260)[3] == 0, "ボタンの色の違い（6）は、しきい値 16 以下なので、印はつかない")
check(count == 9 * 16 + 1, "違う画素は、文字の棒 1 本（9x16）と点 1 つの 145")
res.delete()

print("2回目：しきい値 0（PNG どうしなら、ここから）")
st, res, count = run_get(after, before, threshold=0)
print(f"    違う画素：{count}")
check(st == OK and count == 140 * 40 + 9 * 16 + 1 and px(layer_named(res, "違い（印）"), 370, 260)[3] == 255,
      "しきい値 0 では、ボタンの色の違い（140x40）も拾った")
res.delete()

print("3回目：同じ画像を JPEG（品質 90）で保存し直したものと比べる")
jpg = dst / "page-q90.jpg"
flat = gimp_io.visible_copy(before, "jpeg")
gimp_io.export_image(flat, jpg, "jpeg", 90)
flat.delete()
again = load(jpg)
for t in (0, 16):
    st, res, count = run_get(again, before, threshold=t)
    print(f"    しきい値 {t}：違う画素 {count}（{diff.ratio_text(count, W * H)}）")
    if t == 0:
        check(st == OK and count > 1000, "しきい値 0 では、保存し直しただけで、たくさんの画素が「違う」になった")
    else:
        check(st == OK and count == 0, "しきい値 16 では、保存し直しのざらつきは数えなかった")
    res.delete()
again.delete()

print("4回目：透明なところに、見えない色が残っている 2 枚")
def clear_box(img):
    """左上 100x100 を、色を残したまま不透明度 0 にした画像。"""
    l = img.get_layers()[0]
    l.add_alpha()
    raw = bytearray(px(l, 0, 0, 100, 100))
    raw[3::4] = bytes(100 * 100)
    buf = l.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, 100, 100), "R'G'B'A u8", bytes(raw))
    buf.flush()
    return img
t_before = clear_box(make_page())
t_after = make_page()
l2 = t_after.get_layers()[0]
Gimp.context_push()
fill_rect(t_after, l2, 0, 0, 100, 100, "#00FF00")
Gimp.context_pop()
Gimp.Selection.none(t_after)
clear_box(t_after)
raw_b, raw_a = px(t_before.get_layers()[0], 0, 0, W, H), px(t_after.get_layers()[0], 0, 0, W, H)
naive = sum(1 for i in range(0, len(raw_b), 4) if raw_b[i:i + 4] != raw_a[i:i + 4])
print(f"    4 つの数を、そのまま比べたとき：違う画素 {naive}")
check(naive == 100 * 100, "そのまま比べると、透明な 100x100 の見えない色の違いまで数えた")
st, res, count = run_get(t_after, t_before, threshold=0)
print(f"    プラグイン：違う画素 {count}")
check(st == OK and count == 0, "両方とも完全に透明なところは、同じとみなした（違いなし）")
res.delete()
t_before.delete()
t_after.delete()

print("5回目：違いが小さすぎて、しきい値以下だったとき")
small = make_page(button="#1E6EC8")    # G を 10 だけ変える
st, res, count = run_get(small, before, threshold=16)
check(st == OK and count == 0 and len(res.get_layers()) == 1, "しきい値 16 では、印は1つもつかない（違いなし、ではなく「16 以下」）")
res.delete()
st, res, count = run_get(small, before, threshold=8)
check(st == OK and count == 140 * 40, "しきい値を 8 に下げると、ボタン（140x40）を拾った")
res.delete()
small.delete()

print("6回目：前と後を左右に並べる（ステップ1 の左右比較をまとめた）")
st, res, count = run_get(after, before, layout="side")
print(f"    できた画像：{res.get_width()} x {res.get_height()}")
names = [l.get_name() for l in res.get_layers()]
print("    レイヤー：", names)
check(st == OK and (res.get_width(), res.get_height()) == (2 * W + 24 + 48, H + 28 + 48),
      "前と後を並べた大きさ（まわり 24px・あいだ 24px・見出し 28px）")
bl, al = layer_named(res, "前（比べる前）"), layer_named(res, "後（今の画像）")
print(f"    前の位置：{bl.get_offsets()[1:]}／後の位置：{al.get_offsets()[1:]}")
check(px(bl, 0, 0, W, H) == b_px and px(al, 0, 0, W, H) == a_px, "前と後の画素は、元の画像と同じ")
m = layer_named(res, "違い（印）")
check(m.get_offsets()[1:] == al.get_offsets()[1:] and px(m, 400, 150)[3] == 255, "印は、後の側だけに重ねた")
check(sum(1 for l in res.get_layers() if l.is_text_layer()) == 2, "見出し（前・後）の文字は2つ")
res.delete()

print("7回目：しきい値 16 では足りない場面（品質・色差の間引き・拡大縮小）")
def canvas_px(img):
    flat = gimp_io.visible_copy(img, "png")
    try:
        return px(flat.get_layers()[0], 0, 0, W, H)
    finally:
        flat.delete()


def jpeg_copy(img, path, quality, subsampling="sub-sampling-1x1"):
    """JPEG に保存し直して開く。sub-sampling-1x1 は 3.2.8 の最初の値（色差を間引かない 4:4:4）。"""
    flat = gimp_io.visible_copy(img, "jpeg")
    proc = Gimp.get_pdb().lookup_procedure("file-jpeg-export")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", flat)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    cfg.set_property("quality", quality / 100)
    cfg.set_property("sub-sampling", subsampling)
    for k in ("include-exif", "include-xmp", "include-iptc", "include-thumbnail", "include-comment"):
        cfg.set_property(k, False)
    proc.run(cfg)
    flat.delete()
    return load(path)


print("    file-jpeg-export の sub-sampling の最初の値：", Gimp.get_pdb().lookup_procedure("file-jpeg-export").create_config().get_property("sub-sampling"))
ref = canvas_px(before)
cases = [("JPEG 品質 80（4:4:4）", jpeg_copy(before, dst / "q80.jpg", 80)),
         ("JPEG 品質 90（4:2:0）", jpeg_copy(before, dst / "q90-420.jpg", 90, "sub-sampling-2x2"))]
shrunk = before.duplicate()
shrunk.scale(W // 2, H // 2)
shrunk.scale(W, H)
cases.append(("PNG・50% に縮めて元の大きさへ戻した", shrunk))
re_png = dst / "page-again.png"
flat = gimp_io.visible_copy(before, "png")
gimp_io.export_image(flat, re_png, "png")
flat.delete()
cases.append(("PNG に保存し直しただけ", load(re_png)))
result = {}
for name, im in cases:
    biggest = diff.diff_mask(ref, canvas_px(im), 0)[2]
    st, res, count = run_get(im, before, threshold=16)
    result[name] = (biggest, count)
    print(f"    {name}：いちばん大きい差 {biggest}／しきい値 16 で違う画素 {count}")
    res.delete()
    im.delete()
check(result["JPEG 品質 80（4:4:4）"] == (17, 12), "品質 80 では、いちばん大きい差は 17。しきい値 16 で 12 画素が残った")
check(result["JPEG 品質 90（4:2:0）"][0] == 55 and result["JPEG 品質 90（4:2:0）"][1] > 0,
      "品質 90 でも、色差を間引く 4:2:0 では、いちばん大きい差は 55")
check(result["PNG・50% に縮めて元の大きさへ戻した"][0] == 156, "PNG でも、縮めて戻すと、いちばん大きい差は 156")
check(result["PNG に保存し直しただけ"] == (0, 0), "PNG に保存し直しただけなら、差は 0")

print("断る場面")
for args, props, why in [((after, after), {}, "同じ画像どうし"),
                         ((after, make_page()), dict(color="red"), "#RRGGBB でない色")]:
    st, res, _ = run_get(*args, **props)
    check(st != OK, f"{why}は断った")
wide = Gimp.Image.new(W + 1, H, Gimp.ImageBaseType.RGB)
wl = Gimp.Layer.new(wide, "w", W + 1, H, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL)
wide.insert_layer(wl, None, 0)
st, res, _ = run_get(wide, before)
check(st != OK, "大きさが違う画像（481x320 と 480x320）は断った")
wide.delete()
check(len(Gimp.get_images()) == n_images + 1, "画像は増えていない（断る場面で作った見本の1枚だけ）")
check(px(before.get_layers()[0], 0, 0, W, H) == b_px and px(after.get_layers()[0], 0, 0, W, H) == a_px
      and len(before.get_layers()) == 1 and len(after.get_layers()) == 1, "前と後の画像は、どちらも変わっていない")
check(not Gimp.Selection.bounds(after)[1] and not after.get_channels(), "後の画像に、選択範囲も作業用のチャンネルも残していない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
