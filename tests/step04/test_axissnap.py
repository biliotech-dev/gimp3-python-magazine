# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-35 ほぼ水平・垂直の線をそろえる）。AI のモデルは使わない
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
from gpm_core import axissnap as M
PROC = "plug-in-gpm-axissnap"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("axissnap")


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


def add_named_layer(img, name, data, w, h, above=None):
    layer = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    parent = above.get_parent() if above else None
    pos = img.get_item_position(above) if above else 0
    img.insert_layer(layer, parent, pos)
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


def layer_image(layer):
    w, h = layer.get_width(), layer.get_height()
    im = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    ly = Gimp.Layer.new(im, "元", w, h, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    im.insert_layer(ly, None, 0)
    raw = bytes(layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    buf = ly.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, w, h), "R'G'B'A u8", raw)
    buf.flush()
    ly.update(0, 0, w, h)
    return im


def save_pair(img, layer, path, title, right_caption="あとの見本"):
    W, H = layer.get_width(), layer.get_height()
    scale = max(4, 400 // max(W, 1))
    tw, th = W * scale, H * scale
    left = layer_image(layer)
    work = img.duplicate()
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    out_w, out_h = max(tw * 2 + 80, title_w + 40), th + 130
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    add_preview(out, left, 20, 80, tw, th, "左")
    add_preview(out, work, 40 + tw, 80, tw, th, "右")
    cap1 = Gimp.TextLayer.new(out, "元の絵", font, 16.0, Gimp.Unit.pixel())
    cap2 = Gimp.TextLayer.new(out, right_caption, font, 16.0, Gimp.Unit.pixel())
    out.insert_layer(cap1, None, 0)
    out.insert_layer(cap2, None, 0)
    cap1.set_color(Gegl.Color.new("#444444"))
    cap2.set_color(Gegl.Color.new("#444444"))
    cap1.set_offsets(20, 80 + th + 8)
    cap2.set_offsets(40 + tw, 80 + th + 8)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()
    left.delete()
    work.delete()



W, H = 40, 24
data = solid(W, H, (245, 245, 245), 0)
# ほぼ水平（途中で 1 画素ずれる）
for x in range(4, 30):
    y = 6 if x < 16 else 7
    data = blit(data, W, H, x, y, 1, 1, (20, 20, 20))
# 垂直
for y in range(4, 20):
    data = blit(data, W, H, 34, y, 1, 1, (20, 20, 20))
# ななめ（残る）
data = blit(data, W, H, 8, 14, 1, 1, (20, 20, 20))
data = blit(data, W, H, 9, 15, 1, 1, (20, 20, 20))
data = blit(data, W, H, 10, 16, 1, 1, (20, 20, 20))
img, layer = make_img(W, H, data, "線")
before = layer_hash(layer)

print("0回目：環境設定と、ほぼ水平の線と垂直の線の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：そろえず、暗いところを全部塗った")
naive = M.naive_threshold(data, W, H)
n_ink = sum(1 for i in range(0, len(naive), 4) if naive[i + 3] == 255)
print(f"    二値の不透明：{n_ink}")
check(n_ink >= 30, "失敗の見本では、暗い画素を全部塗った")

print("失敗 2：間取りの清書にしようとした")
try:
    M.refuse_plan()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("間取り" in msg, "間取りの清書にはならないと断った")

print("失敗 3：暗い線がない")
try:
    M.snap(solid(W, H, (245, 245, 245), 0), W, H)
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("見つかりませんでした" in msg, "暗い線がないときは断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], thresh=80, mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and "水平" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーにそろえる")
st, n, lines = run(img, [layer], thresh=80, mode="apply")
show(lines)
snapped = next(L for L in img.get_layers() if L.get_name() == "そろえた線")
# 水平線は 1 行にそろっている
ys = [y for y in range(H) if any(layer_px(snapped, x, y)[3] == 255 and 4 <= x < 30 for x in range(W))]
print(f"    水平の行：{ys}")
print(f"    垂直の画素：{layer_px(snapped, 34, 10)}")
check(st == OK and layer_hash(layer) == before and len([y for y in ys if 5 <= y <= 8]) == 1
      and layer_px(snapped, 34, 10) == [40, 40, 40, 255],
      "線をそろえ、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer], thresh=80, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "axissnap.png").is_file()
      and (dst / "axissnap.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], thresh=80, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], thresh=80, mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
# ななめだけ
diag, dl = make_img(W, H, blit(blit(blit(solid(W, H, (245, 245, 245), 0), W, H, 8, 8, 1, 1, (20, 20, 20)), W, H, 9, 9, 1, 1, (20, 20, 20)), W, H, 10, 10, 1, 1, (20, 20, 20)), "ななめ")
st, n, lines = run(diag, [dl], thresh=80, mode="apply")
print(f"    ななめだけの絵： {lines[0]}")
res.append(st != OK)
diag.delete()
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-axissnap.png",
              "ほぼ水平・垂直の線をそろえる（間取りの清書にはならない）",
              "そろえた線の見本")
img.delete()
print("GPM-TEST-OK")
