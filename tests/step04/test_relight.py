# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-12 光の向きを足す）。AI のモデルは使わない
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
from gpm_core import depthuse as D
PROC = "plug-in-gpm-relight"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("relight")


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
data = solid(W, H, (160, 160, 160))
hs = D.bump_height(W, H, 40, 30, 20)
height = bytes([c for v in hs for c in (v, v, v, 255)])
img, color = make_img(W, H, data, "色")
# 高さは下、色は上
ht = add_named_layer(img, "高さ", height, W, H, above=None)
# add_named_layer with above=None inserts at 0 (top). We want height at bottom.
# Reorder: move 高さ below 色. After insert at 0, 高さ is top. Move it down.
img.reorder_item(ht, None, 1)
# layers: 0 色, 1 高さ
before = layer_hash(color)

print("0回目：環境設定と、小山に光を足す見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：向きを見ず、全面に同じ明るさを足した")
flat = D.naive_flat_light(data, W, H, 40)
lit = D.shade(data, W, H, hs, 180, 35)
print(f"    全面加算の左と右：{flat[(30*W+24)*4]} と {flat[(30*W+56)*4]}、左からの光：{lit[(30*W+24)*4]} と {lit[(30*W+56)*4]}")
check(flat[(30 * W + 24) * 4] == flat[(30 * W + 56) * 4] and lit[(30 * W + 24) * 4] > lit[(30 * W + 56) * 4],
      "全面加算では左右が同じで、左からの光では小山の左が明るい")

print("失敗 2：深さのモデルを、その場で取ろうとした")
try:
    D.refuse_real_model("https://example.com/midas.onnx")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
check(refused and "モデル" in msg, "モデルの URL を渡しても、取らずに断った")

print("失敗 3：光の仰角を範囲の外にした")
try:
    D.light_vector(180, 120)
    eref = False
    emsg = ""
except D.DepthUseError as e:
    eref = True
    emsg = str(e)
print(f"    {emsg}")
check(eref and "仰角" in emsg, "仰角が範囲外だと断った")

print("1回目：見るだけ")
st, n, lines = run(img, [color], height_mode="below", azimuth=180, elevation=35)
show(lines)
check(st == OK and n == 0 and layer_hash(color) == before and D.NOTE_LIGHT in lines,
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに光を足す")
st, n, lines = run(img, [color], height_mode="below", azimuth=180, elevation=35, mode="apply")
show(lines)
lit_l = next(l for l in img.get_layers() if l.get_name() == "光を足したところ")
print(f"    左：{layer_px(lit_l, 24, 30)}、右：{layer_px(lit_l, 56, 30)}")
check(st == OK and layer_hash(color) == before and layer_px(lit_l, 24, 30)[0] > layer_px(lit_l, 56, 30)[0],
      "左からの光で小山の左が明るく、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [color], height_mode="below", azimuth=180, elevation=35, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "lit.png").is_file()
      and (dst / "lit.png").read_bytes().startswith(b"\x89PNG") and layer_hash(color) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [color], height_mode="below", azimuth=180, elevation=35, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [ht], height_mode="below", azimuth=180, elevation=35, mode="apply")
print(f"    一番下のレイヤー（下が無い）： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], height_mode="below", azimuth=180, elevation=35)
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(color) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, color, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-relight.png",
              "光の向きを足す（深さのモデルは使わない）",
              "左から光を当てた見本")
img.delete()
print("GPM-TEST-OK")
