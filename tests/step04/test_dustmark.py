# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-40 同じ位置の暗い点を探す）。AI のモデルは使わない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import dustmark as M
PROC = "plug-in-gpm-dustmark"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("dustmark")


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    if drawables:
        cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), 0, [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def show(lines):
    for l in lines:
        print("    " + l)


def solid(w, h, rgb, a=255):
    r, g, b = rgb
    return bytes([r, g, b, a] * (w * h))


def blit(base, w, h, x, y, bw, bh, rgb, a=255):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, a))
    return bytes(px)


def make_img(w, h, data, name="見本"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, 0)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", data)
    buf.flush()
    layer.update(0, 0, w, h)
    return img, layer


def add_named_layer(img, name, data, w, h, pos=0):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(layer, None, pos)
    buf = layer.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", data)
    buf.flush()
    layer.update(0, 0, w, h)
    return layer


def layer_hash(layer):
    w, h = layer.get_width(), layer.get_height()
    return hashlib.sha256(bytes(layer.get_buffer().get(
        Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def layer_px(layer, x, y):
    return list(bytes(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE)))


def add_preview(dest, src_img, x, y, tw, th, name):
    tmp = Gimp.Image.new(src_img.get_width(), src_img.get_height(), Gimp.ImageBaseType.RGB)
    vis = Gimp.Layer.new_from_visible(src_img, tmp, name)
    tmp.insert_layer(vis, None, 0)
    tmp.scale(tw, th)
    copied = Gimp.Layer.new_from_visible(tmp, dest, name)
    dest.insert_layer(copied, None, 0)
    copied.set_offsets(x, y)
    tmp.delete()


def save_two(left_img, right_img, path, title, left_caption="元の絵", right_caption="あとの見本"):
    lw, lh = left_img.get_width(), left_img.get_height()
    rw, rh = right_img.get_width(), right_img.get_height()
    scale = max(4, 400 // max(max(lw, rw), 1))
    tw, th = lw * scale, lh * scale
    tw2, th2 = rw * scale, rh * scale
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    out_w = max(tw + tw2 + 80, title_w + 40)
    out_h = max(th, th2) + 130
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    add_preview(out, left_img, 20, 80, tw, th, "左")
    add_preview(out, right_img, 40 + tw, 80, tw2, th2, "右")
    cap1 = Gimp.TextLayer.new(out, left_caption, font, 16.0, Gimp.Unit.pixel())
    cap2 = Gimp.TextLayer.new(out, right_caption, font, 16.0, Gimp.Unit.pixel())
    out.insert_layer(cap1, None, 0)
    out.insert_layer(cap2, None, 0)
    cap1.set_color(Gegl.Color.new("#444444"))
    cap2.set_color(Gegl.Color.new("#444444"))
    cap1.set_offsets(20, 80 + max(th, th2) + 8)
    cap2.set_offsets(40 + tw, 80 + max(th, th2) + 8)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()





W, H = 40, 28
frames = []
bgs = ((200, 200, 190), (180, 210, 195), (195, 185, 210))
for i, bg in enumerate(bgs):
    im = solid(W, H, bg)
    # 同じ位置の塵
    im = blit(im, W, H, 8, 6, 2, 2, (20, 20, 20))
    if i == 0:
        im = blit(im, W, H, 28, 18, 2, 2, (20, 20, 20))
    if i == 2:
        im = blit(im, W, H, 20, 12, 10, 8, (30, 30, 30))
    # 景色が少し違う横帯
    im = blit(im, W, H, 0, 22 + (i % 2), W, 3, (80 + i * 20, 140, 90))
    frames.append(im)

# 上から 1,2,3
img, l3 = make_img(W, H, frames[2], "3")
l2 = add_named_layer(img, "2", frames[1], W, H, 0)
l1 = add_named_layer(img, "1", frames[0], W, H, 0)
layers = [l1, l2, l3]
befores = [layer_hash(L) for L in layers]

print("0回目：環境設定と、3 枚の写真の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：1 枚だけで、暗い画素を全部印にした")
naive = M.naive_one(frames[0], W, H, 80)
print(f"    塵の位置：{list(naive[(6 * W + 8) * 4:(6 * W + 8) * 4 + 4])}")
print(f"    1 枚目だけの点：{list(naive[(18 * W + 28) * 4:(18 * W + 28) * 4 + 4])}")
check(list(naive[(6 * W + 8) * 4:(6 * W + 8) * 4 + 4])[:3] == [200, 30, 30]
      and list(naive[(18 * W + 28) * 4:(18 * W + 28) * 4 + 4])[:3] == [200, 30, 30],
      "失敗の見本では、1 枚目の暗い点を両方とも印にした")

print("失敗 2：ゴミ取りにしようとした")
try:
    M.refuse_clean()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("ゴミ取りにはなりません" in msg, "ゴミ取りではないと断った")

print("失敗 3：1 枚だけ")
try:
    M.marks([(frames[0], W, H)])
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("2〜6" in msg, "1 枚だけのときは断った")

print("1回目：見るだけ")
st, n, lines = run(img, layers, delta=30, mode="preview")
show(lines)
check(st == OK and n == 0 and [layer_hash(L) for L in layers] == befores
      and "同じ位置の暗い点を 1 個" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに印を付ける")
st, n, lines = run(img, layers, delta=30, mode="apply")
show(lines)
mark = next(L for L in img.get_layers() if L.get_name() == "同じ位置の印")
# 塵の近くに赤い十字
near = any(layer_px(mark, x, y)[:3] == [200, 30, 30] for y in range(4, 10) for x in range(6, 12))
other = any(layer_px(mark, x, y)[:3] == [200, 30, 30] for y in range(16, 22) for x in range(26, 32))
print(f"    塵の近くの印：{near}")
print(f"    1 枚目だけの点の印：{other}")
check(st == OK and [layer_hash(L) for L in layers] == befores and near and not other,
      "同じ位置だけに印を付け、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, layers, delta=30, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "dustmark.png").is_file()
      and (dst / "dustmark.png").read_bytes().startswith(b"\x89PNG") and layer_hash(l1) == befores[0],
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, layers, delta=30, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
one, ol = make_img(W, H, frames[0], "だけ")
st, n, lines = run(one, [ol], delta=30, mode="preview")
print(f"    レイヤーが 1 つ： {lines[0]}")
res.append(st != OK)
one.delete()
wide = add_named_layer(img, "幅違い", solid(W + 4, H, (200, 200, 200)), W + 4, H, 0)
st, n, lines = run(img, [l1, wide], delta=30, mode="preview")
print(f"    大きさが違う絵： {lines[0]}")
res.append(st != OK)
img.remove_layer(wide)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(l1) == befores[0],
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    left, _ = make_img(W, H, frames[0], "1枚")
    # 右は 1 枚目の上に印
    for L in img.get_layers():
        if L.get_name() not in ("1", "同じ位置の印"):
            L.set_visible(False)
    save_two(left, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-dustmark.png",
             "同じ位置の暗い点を探す（センサーのゴミ取りにはならない）",
             "1 枚目の写真", "同じ位置に印を付けた見本")
    left.delete()
img.delete()
print("GPM-TEST-OK")
