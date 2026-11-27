# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-20 パスを重ねて合体・型抜きする）。AI のモデルは使わない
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
from gpm_core import pathbool as PB
PROC = "plug-in-gpm-pathbool"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("pathbool")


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
bg = solid(W, H, (240, 240, 240))
img, layer = make_img(W, H, bg, "地")
before = layer_hash(layer)


def rect_path(name, x, y, bw, bh):
    p = Gimp.Path.new(img, name)
    pts = [(x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh)]
    flat = []
    for px, py in pts:
        flat += [px, py, px, py, px, py]
    p.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, True)
    img.insert_path(p, None, 0)
    return p


a = rect_path("左", 8, 10, 36, 24)
b = rect_path("右", 28, 18, 36, 24)
img.set_selected_paths([a, b])

print("0回目：環境設定と、重なる 2 つの四角パス")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：演算せず、2 つの多角形をそのまま返した")
na, nb = PB.naive_overlay([(8, 10), (44, 10), (44, 34), (8, 34)], [(28, 18), (64, 18), (64, 42), (28, 42)])
print(f"    そのまま返した先頭：{na[0]} と {nb[0]}")
check(na[0] == (8, 10) and nb[0] == (28, 18), "失敗の見本では、2 つの形をそのまま返した")

print("失敗 2：外の演算ライブラリを使おうとした")
try:
    PB.refuse_lib()
    refused, msg = False, ""
except PB.PathBoolError as e:
    refused, msg = True, str(e)
print(f"    {msg}")
check(refused and "shapely" in msg, "外の演算ライブラリは使わずに断った")

print("失敗 3：重ならない 2 つのパスで型抜きした")
sep_a, sep_b = [(2, 2), (10, 2), (10, 10), (2, 10)], [(50, 40), (70, 40), (70, 50), (50, 50)]
try:
    PB.operate(sep_a, sep_b, "intersect", W, H)
    zref, zmsg = False, ""
except PB.PathBoolError as e:
    zref, zmsg = True, str(e)
print(f"    {zmsg}")
check(zref, "重なりが空だと断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], op="union")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and PB.NOTE in lines
      and not any(p.get_name() == "演算したパス" for p in (img.get_paths() or [])),
      "見るだけでは、画素もパスも変えず、目安だけを出した")

print("2回目：新しいパスに出す")
st, n, lines = run(img, [layer], op="union", mode="apply")
show(lines)
outp = next(p for p in img.get_paths() if p.get_name() == "演算したパス")
outl = next(l for l in img.get_layers() if l.get_name() == "演算したところ")
print(f"    パスの点：{len(outp.stroke_get_points(outp.get_strokes()[0])[1]) // 6}、塗った画素：{layer_px(outl, 20, 16)}")
check(st == OK and layer_hash(layer) == before and layer_px(outl, 20, 16)[3] == 255
      and layer_px(outl, 2, 2)[3] == 0,
      "合体したパスと塗ったレイヤーを足し、元の画素は変わっていない")

print("3回目：書き出す")
img.set_selected_paths([a, b])
st, n, lines = run(img, [layer], op="union", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "bool.png").is_file()
      and (dst / "bool.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], mode="write", op="union")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
img.set_selected_paths([a])
st, n, lines = run(img, [layer], mode="apply", op="union")
print(f"    パスが 1 つ： {lines[0]}")
res.append(st != OK)
img.set_selected_paths([])
st, n, lines = run(img, [layer], mode="apply", op="union")
print(f"    パスを選んでいない： {lines[0]}")
res.append(st != OK)
img.set_selected_paths([a, b])
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-pathbool.png",
              "パスを重ねて合体する（外の演算ライブラリは使わない）",
              "2 つの四角を合体した見本")
img.delete()
print("GPM-TEST-OK")
