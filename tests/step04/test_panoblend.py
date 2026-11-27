# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-15 ずらして重ねる）。AI のモデルは使わない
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
from gpm_core import panoblend as P
PROC = "plug-in-gpm-panoblend"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("panoblend")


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




# 土台 50×60（左が赤、右 20 画素が緑）、上 50×60（左 20 画素が緑、右が青）。横に 30 ずらすと 80×60
wa = wb = 50
ha = hb = 60
a = solid(wa, ha, (200, 40, 40))
a = blit(a, wa, ha, 30, 0, 20, ha, (40, 200, 40))
b = solid(wb, hb, (40, 40, 200))
b = blit(b, wb, hb, 0, 0, 20, hb, (40, 200, 40))
img, base = make_img(wa, ha, a, "土台")
# 画像はまず 50×60。上のレイヤーを足す
top = add_named_layer(img, "右の絵", b, wb, hb, above=base)
before_a = layer_hash(base)
before_b = layer_hash(top)

print("0回目：環境設定と、2 枚をずらして重ねる見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：ずらさず (0,0) に重ね、上の絵で下を覆った")
stacked = P.naive_stack(a, wa, ha, b, wb, hb)
print(f"    (0,0) に重ねた左上：{list(stacked[0:3])}")
check(list(stacked[0:3]) == [40, 200, 40], "ずらさないと、左上は上の絵の緑になり、下の赤は隠れる")

print("失敗 2：自動でつなぎ目を探そうとした")
try:
    P.refuse_stitcher()
    refused = False
    msg = ""
except P.PanoBlendError as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
check(refused and "自動" in msg, "自動のつなぎ合わせは使わずに断った")

print("失敗 3：ずらす距離 0 のまま重ねようとした")
try:
    P.place_and_blend(a, wa, ha, b, wb, hb, 0, 0)
    zref = False
    zmsg = ""
except P.PanoBlendError as e:
    zref = True
    zmsg = str(e)
print(f"    {zmsg}")
check(zref and "0" in zmsg, "ずらす距離が 0 だと断った")

print("1回目：見るだけ")
st, n, lines = run(img, [top], offset_x=30, offset_y=0)
show(lines)
check(st == OK and n == 0 and layer_hash(base) == before_a and layer_hash(top) == before_b and P.NOTE in lines,
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに重ねる")
st, n, lines = run(img, [top], offset_x=30, offset_y=0, mode="apply")
show(lines)
joined = next(l for l in img.get_layers() if l.get_name() == "重ねたところ")
print(f"    左：{layer_px(joined, 8, 30)}、右：{layer_px(joined, 72, 30)}、重なり：{layer_px(joined, 40, 30)}")
check(st == OK and layer_hash(base) == before_a and layer_hash(top) == before_b
      and layer_px(joined, 8, 30)[:3] == [200, 40, 40]
      and layer_px(joined, 72, 30)[:3] == [40, 40, 200]
      and layer_px(joined, 40, 30)[1] > 100,
      "左は土台の赤、右は上の青、重なりは混ざり、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [top], offset_x=30, offset_y=0, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "joined.png").is_file()
      and (dst / "joined.png").read_bytes().startswith(b"\x89PNG") and layer_hash(base) == before_a,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [top], offset_x=0, offset_y=0, mode="apply")
print(f"    距離 0： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [top], offset_x=30, offset_y=0, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [base], offset_x=30, offset_y=0, mode="apply")
print(f"    一番下のレイヤー（下が無い）： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(base) == before_a,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 適用後のキャンバスは 80×60。左は土台だけ、右は重ねた結果（縦横比を変えずに並べる）
    joined = next(l for l in img.get_layers() if l.get_name() == "重ねたところ")
    left_img = Gimp.Image.new(80, 60, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(left_img, None, "地", 0, 0, 80, 60, "#F7F4EF")
    # 土台を (0,0) に置く
    src = layer_image(base)
    vis = Gimp.Layer.new_from_visible(src, left_img, "土台")
    left_img.insert_layer(vis, None, 0)
    vis.set_offsets(0, 0)
    src.delete()
    # 一時的に left_img を「元」、img を「あと」として同じ 80×60 で並べる
    path = Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-panoblend.png"
    scale = max(4, 400 // 80)
    tw, th = 80 * scale, 60 * scale
    out_w, out_h = tw * 2 + 80, th + 130
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    title = "ずらして重ねる（自動のつなぎ合わせはしない）"
    tlayer = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(tlayer, None, 0)
    tlayer.set_color(Gegl.Color.new("#222222"))
    tlayer.set_offsets(20, 16)
    add_preview(out, left_img, 20, 80, tw, th, "左")
    add_preview(out, img, 40 + tw, 80, tw, th, "右")
    cap1 = Gimp.TextLayer.new(out, "元の絵（土台）", font, 16.0, Gimp.Unit.pixel())
    cap2 = Gimp.TextLayer.new(out, "30 画素ずらして重ねた見本", font, 16.0, Gimp.Unit.pixel())
    out.insert_layer(cap1, None, 0)
    out.insert_layer(cap2, None, 0)
    cap1.set_color(Gegl.Color.new("#444444"))
    cap2.set_color(Gegl.Color.new("#444444"))
    cap1.set_offsets(20, 80 + th + 8)
    cap2.set_offsets(40 + tw, 80 + th + 8)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()
    left_img.delete()
img.delete()
print("GPM-TEST-OK")
