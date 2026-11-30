# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-33 上下の画面を重なりでつなぐ）。AI のモデルは使わない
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
from gpm_core import vjoin as M
PROC = "plug-in-gpm-vjoin"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("vjoin")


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
# 上：上半分赤、下 8 行緑
top = blit(solid(W, H, (200, 40, 40)), W, H, 0, 16, W, 8, (40, 160, 40))
# 下：上 8 行緑、残り青
bot = blit(solid(W, H, (40, 80, 200)), W, H, 0, 0, W, 8, (40, 160, 40))
img, upper = make_img(W, H, top, "上")
lower = add_named_layer(img, "下", bot, W, H)
# insert_layer with pos=0 puts lower on top; we want 上 then 下 visually (上 is first screenshot)
# add_named_layer with above=None inserts at 0, so lower is now above upper. Reorder:
img.reorder_item(upper, None, 0)
img.reorder_item(lower, None, 1)
before_u = layer_hash(upper)
before_l = layer_hash(lower)

print("0回目：環境設定と、上下 8 行が重なる 2 枚の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：重なりを見ず、そのまま縦に並べた")
naive, nw, nh = M.naive_stack([(top, W, H), (bot, W, H)])
print(f"    そのままの高さ：{nh}")
check(nh == 48, "失敗の見本では、重なりを除かず 48 画素の高さにした")

print("失敗 2：つなぎ合わせのツールを使おうとした")
try:
    M.refuse_lib()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("Stitcher" in msg, "つなぎ合わせのツールは使わずに断った")

print("失敗 3：1 枚だけでつなごうとした")
try:
    M.join([(top, W, H)])
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("2〜6" in msg, "1 枚は断った")

print("1回目：見るだけ")
st, n, lines = run(img, [upper, lower], mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(upper) == before_u and layer_hash(lower) == before_l
      and "重なり 8" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーにつなぐ")
st, n, lines = run(img, [upper, lower], mode="apply")
show(lines)
joined = next(L for L in img.get_layers() if L.get_name() == "つないだところ")
print(f"    つないだ大きさ：{joined.get_width()}×{joined.get_height()}")
print(f"    つなぎ目の下の画素：{layer_px(joined, 0, 24)}")
check(st == OK and layer_hash(upper) == before_u and joined.get_height() == 40
      and layer_px(joined, 0, 24) == [40, 80, 200, 255],
      "重なりでつなぎ、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [upper, lower], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "vjoin.png").is_file()
      and (dst / "vjoin.png").read_bytes().startswith(b"\x89PNG") and layer_hash(upper) == before_u,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [upper, lower], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [upper], mode="preview")
# 1 枚だけ渡しても、画像に 2 枚あればフォールバックする可能性がある。
# 下のレイヤーを外して 1 枚だけの画像で試す。
one, ol = make_img(W, H, top, "だけ")
st, n, lines = run(one, [ol], mode="preview")
print(f"    レイヤーが 1 つ： {lines[0]}")
res.append(st != OK)
one.delete()
# 幅が違う
wide = add_named_layer(img, "幅違い", solid(30, H, (10, 10, 10)), 30, H)
st, n, lines = run(img, [upper, wide], mode="preview")
print(f"    幅が違う絵： {lines[0]}")
res.append(st != OK)
img.remove_layer(wide)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(upper) == before_u,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 見本は、つないだレイヤーが見える状態
    save_pair(img, upper, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-vjoin.png",
              "上下の画面を重なりでつなぐ（つなぎ合わせのモデルは使わない）",
              "重なりでつないだ見本")
img.delete()
print("GPM-TEST-OK")
