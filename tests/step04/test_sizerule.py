# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-24 決めた規則でサイズごとに置き直す）。AI のモデルは使わない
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
from gpm_core import sizerule as S
PROC = "plug-in-gpm-sizerule"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("sizerule")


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




W, H = 40, 20
data = solid(W, H, (200, 40, 40))
img, layer = make_img(W, H, data, "元")
before = layer_hash(layer)

print("0回目：環境設定と、40×20 の赤い見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：縦横比を無視して枠いっぱいに伸ばした")
stretched = S.naive_stretch(data, W, H, 20, 20)
fitted = S.place(data, W, H, 20, 20, "center")
trans = sum(1 for i in range(0, len(fitted), 4) if fitted[i + 3] == 0)
print(f"    伸ばした不透明：{sum(1 for i in range(0, len(stretched), 4) if stretched[i+3]==255)}、収めた余白：{trans}")
check(trans > 0 and all(stretched[i + 3] == 255 for i in range(0, len(stretched), 4)),
      "伸ばすと余白がなく、収めると余白が残る")

print("失敗 2：足りない部分を描き足そうとした")
try:
    S.refuse_generate()
    gref, gmsg = False, ""
except S.SizeRuleError as e:
    gref, gmsg = True, str(e)
print(f"    {gmsg}")
check(gref and "描き足し" in gmsg, "描き足しと自動の切り抜きは断った")

print("失敗 3：枠の大きさが 0")
try:
    S.check_size(0, 20)
    zref, zmsg = False, ""
except S.SizeRuleError as e:
    zref, zmsg = True, str(e)
print(f"    {zmsg}")
check(zref, "大きさ 0 は断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], width=20, height=20, anchor="center")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and S.NOTE in lines
      and img.get_width() == W and img.get_height() == H,
      "見るだけでは、画素もキャンバスも変わらず、目安だけを出した")

print("2回目：新しいレイヤーに置く")
st, n, lines = run(img, [layer], width=20, height=20, anchor="center", mode="apply")
show(lines)
out = next(l for l in img.get_layers() if l.get_name() == "置き直したところ")
print(f"    レイヤーの大きさ：{out.get_width()}×{out.get_height()}、中央：{layer_px(out, 10, 10)}")
check(st == OK and layer_hash(layer) == before and out.get_width() == 20 and out.get_height() == 20
      and layer_px(out, 10, 10)[0] > 150,
      "20×20 の枠に置き、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer], width=20, height=20, anchor="center", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "sized.png").is_file()
      and (dst / "sized.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], width=20, height=20, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], width=20, height=20)
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
st, n, lines = run(img, [layer], width=4000, height=4000)
print(f"    枠が大きすぎる： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 右は 20×20 の正方形で出し、上下の余白が見えるようにする（元のキャンバスに重ねると余白が赤で埋まる）
    fitted = next(l for l in img.get_layers() if l.get_name() == "置き直したところ")
    fw, fh = fitted.get_width(), fitted.get_height()
    right = Gimp.Image.new(fw, fh, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(right, None, "地", 0, 0, fw, fh, "#FFFFFF")
    raw = bytes(fitted.get_buffer().get(
        Gegl.Rectangle.new(0, 0, fw, fh), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
    ly = Gimp.Layer.new(right, "収めた", fw, fh, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    right.insert_layer(ly, None, 0)
    buf = ly.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, fw, fh), "R'G'B'A u8", raw)
    buf.flush()
    ly.update(0, 0, fw, fh)
    left = layer_image(layer)
    lw, lh = layer.get_width(), layer.get_height()
    lscale = max(4, 400 // max(lw, 1))
    rscale = max(4, 400 // max(fw, 1))
    ltw, lth = lw * lscale, lh * lscale
    rtw, rth = fw * rscale, fh * rscale
    out_w, out_h = 20 + ltw + 40 + rtw + 20, 80 + max(lth, rth) + 50
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    title = "決めた規則でサイズごとに置き直す（自動の切り抜きモデルは使わない）"
    tlayer = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(tlayer, None, 0)
    tlayer.set_color(Gegl.Color.new("#222222"))
    tlayer.set_offsets(20, 16)
    add_preview(out, left, 20, 80, ltw, lth, "左")
    rx, ry = 20 + ltw + 40, 80
    add_preview(out, right, rx, ry, rtw, rth, "右")
    for name, x, y, w, h in (
        ("枠上", rx, ry, rtw, 3),
        ("枠下", rx, ry + rth - 3, rtw, 3),
        ("枠左", rx, ry, 3, rth),
        ("枠右", rx + rtw - 3, ry, 3, rth),
    ):
        gimp_io.add_rect_layer(out, None, name, x, y, w, h, "#444444")
    cap1 = Gimp.TextLayer.new(out, "元の絵", font, 16.0, Gimp.Unit.pixel())
    cap2 = Gimp.TextLayer.new(out, "20×20 の枠に収めた見本", font, 16.0, Gimp.Unit.pixel())
    out.insert_layer(cap1, None, 0)
    out.insert_layer(cap2, None, 0)
    cap1.set_color(Gegl.Color.new("#444444"))
    cap2.set_color(Gegl.Color.new("#444444"))
    cap1.set_offsets(20, 80 + lth + 8)
    cap2.set_offsets(rx, 80 + rth + 8)
    out.flatten()
    gimp_io.export_image(out, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-sizerule.png", "png")
    out.delete()
    left.delete()
    right.delete()
img.delete()
print("GPM-TEST-OK")
