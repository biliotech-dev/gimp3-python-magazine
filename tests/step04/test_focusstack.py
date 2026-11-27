# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-16 ピントの合った画素を重ねる）。AI のモデルは使わない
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
from gpm_core import focusstack as FS
PROC = "plug-in-gpm-focusstack"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("focusstack")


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


def blit(base, w, h, x, y, bw, bh, rgb):
    px = bytearray(base)
    r, g, b = rgb
    for yy in range(bh):
        for xx in range(bw):
            i = ((y + yy) * w + (x + xx)) * 4
            px[i:i + 4] = bytes((r, g, b, 255))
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
    out_w, out_h = tw * 2 + 80, th + 130
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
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




W, H = 80, 60
soft = solid(W, H, (200, 200, 200))
a = blit(soft, W, H, 14, 10, 4, 40, (20, 20, 20))
b = blit(soft, W, H, 60, 10, 4, 40, (20, 20, 20))
img, layer_a = make_img(W, H, a, "手前")
layer_b = add_named_layer(img, "奥", b, W, H, above=layer_a)
img.reorder_item(layer_a, None, 0)
before_a, before_b = layer_hash(layer_a), layer_hash(layer_b)

print("0回目：環境設定と、ピントの位置が違う 2 枚の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：全部のレイヤーを平均した")
avg = FS.naive_average([a, b], W, H)
stacked = FS.stack_sharpest([a, b], W, H)
print(f"    平均の左の線：{list(avg[(30*W+16)*4:(30*W+16)*4+3])}、重ねた左の線：{list(stacked[(30*W+16)*4:(30*W+16)*4+3])}")
check(avg[(30 * W + 16) * 4] > 80 and stacked[(30 * W + 16) * 4] < 40 and stacked[(30 * W + 62) * 4] < 40,
      "平均だと線が灰色に寄り、重ねると左右の線がどちらも暗い")

print("失敗 2：深さのモデルを、その場で取ろうとした")
try:
    FS.refuse_real_model("https://example.com/depth.onnx")
    refused, msg = False, ""
except Exception as e:
    refused, msg = True, str(e)
print(f"    {msg}")
check(refused and "モデル" in msg, "モデルの URL を渡しても、取らずに断った")

print("失敗 3：1 枚だけで重ねようとした")
try:
    FS.check_layers([(W, H)])
    zref, zmsg = False, ""
except FS.FocusStackError as e:
    zref, zmsg = True, str(e)
print(f"    {zmsg}")
check(zref and "2" in zmsg, "1 枚だけでは断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer_a, layer_b])
show(lines)
check(st == OK and n == 0 and layer_hash(layer_a) == before_a and layer_hash(layer_b) == before_b and FS.NOTE in lines,
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに重ねる")
st, n, lines = run(img, [layer_a, layer_b], mode="apply")
show(lines)
out = next(l for l in img.get_layers() if l.get_name() == "重ねたところ")
print(f"    左：{layer_px(out, 16, 30)}、右：{layer_px(out, 62, 30)}")
check(st == OK and layer_hash(layer_a) == before_a and layer_px(out, 16, 30)[0] < 40 and layer_px(out, 62, 30)[0] < 40,
      "左右の線がどちらも残り、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer_a, layer_b], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "stacked.png").is_file()
      and (dst / "stacked.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer_a) == before_a,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
one, only = make_img(W, H, a, "1枚")
st, n, lines = run(one, [only], mode="apply")
print(f"    1 枚だけ： {lines[0]}")
res.append(st != OK)
one.delete()
st, n, lines = run(img, [layer_a, layer_b], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
small = add_named_layer(img, "小さい", solid(40, 30, (20, 20, 20)), 40, 30, above=layer_a)
st, n, lines = run(img, [layer_a, small], mode="apply")
print(f"    大きさが違う： {lines[0]}")
res.append(st != OK)
img.remove_layer(small)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer_a) == before_a,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer_a, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-focusstack.png",
              "ピントの合った画素を重ねる（深さのモデルは使わない・位置は自動では合わせない）",
              "2 枚を重ねた見本")
img.delete()
print("GPM-TEST-OK")
