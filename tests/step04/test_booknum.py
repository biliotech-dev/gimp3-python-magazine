# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-39 ページに番号を打ち、見開きに並べる）。AI のモデルは使わない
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
from gpm_core import booknum as M
PROC = "plug-in-gpm-booknum"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("booknum")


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





W, H = 32, 40
colors = [(220, 90, 90), (90, 180, 90), (90, 90, 210), (210, 200, 80)]
# 上から 1,2,3,4 になるよう、後ろのページから積む（pos=0 が一番上）
img, l4 = make_img(W, H, solid(W, H, colors[3]), "4")
l3 = add_named_layer(img, "3", solid(W, H, colors[2]), W, H, 0)
l2 = add_named_layer(img, "2", solid(W, H, colors[1]), W, H, 0)
l1 = add_named_layer(img, "1", solid(W, H, colors[0]), W, H, 0)
layers = [l1, l2, l3, l4]
befores = [layer_hash(L) for L in layers]

print("0回目：環境設定と、4 ページの見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：どのページにも同じ番号を打った")
naive = M.naive_same_number([(solid(W, H, c), W, H) for c in colors], 1)
# すべて左下にインクがある（left=True）
def has_ink(data, left=True):
    xs = range(0, 10) if left else range(W - 10, W)
    for y in range(H - 10, H):
        for x in xs:
            i = (y * W + x) * 4
            if list(data[i:i + 3]) == [20, 20, 20]:
                return True
    return False
print(f"    1 ページ目の左下：{has_ink(naive[0], True)}")
check(all(has_ink(p, True) for p in naive), "失敗の見本では、どのページも左下に同じ打ち方をした")

print("失敗 2：印刷所の面付けにしようとした")
try:
    M.refuse_printshop()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("印刷所の面付けそのものにはなりません" in msg, "印刷所の面付けではないと断った")

print("失敗 3：1 ページだけ")
try:
    M.stamp([(solid(W, H, colors[0]), W, H)], 1)
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("2〜8" in msg, "1 ページだけのときは断った")

print("1回目：見るだけ")
st, n, lines = run(img, layers, start=1, mode="preview")
show(lines)
check(st == OK and n == 0 and [layer_hash(L) for L in layers] == befores
      and "見開き 2 枚" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに並べる")
st, n, lines = run(img, layers, start=1, mode="apply")
show(lines)
sheet = next(L for L in img.get_layers() if L.get_name() == "見開き")
print(f"    見開きの大きさ：{sheet.get_width()}×{sheet.get_height()}")
print(f"    左上の画素：{layer_px(sheet, 2, 2)}")
# 右上は 2 ページ目（緑）
print(f"    右上の画素：{layer_px(sheet, W + 2 + 2, 2)}")
check(st == OK and [layer_hash(L) for L in layers] == befores
      and sheet.get_width() == W * 2 + 2 and layer_px(sheet, 2, 2)[:3] == [220, 90, 90]
      and layer_px(sheet, W + 4, 2)[:3] == [90, 180, 90],
      "見開きに並べ、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, layers, start=1, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "booknum.png").is_file()
      and (dst / "booknum.png").read_bytes().startswith(b"\x89PNG") and layer_hash(l1) == befores[0],
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, layers, start=1, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
one, ol = make_img(W, H, solid(W, H, colors[0]), "だけ")
st, n, lines = run(one, [ol], start=1, mode="preview")
print(f"    レイヤーが 1 つ： {lines[0]}")
res.append(st != OK)
one.delete()
wide = add_named_layer(img, "幅違い", solid(W + 4, H, (10, 10, 10)), W + 4, H, 0)
st, n, lines = run(img, [l1, wide], start=1, mode="preview")
print(f"    大きさが違う絵： {lines[0]}")
res.append(st != OK)
img.remove_layer(wide)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(l1) == befores[0],
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 左は番号なしの 1・2 を横に、右は見開きレイヤーだけ
    left = Gimp.Image.new(W * 2 + 2, H, Gimp.ImageBaseType.RGB)
    a = add_named_layer(left, "1", solid(W, H, colors[0]), W, H, 0)
    b = add_named_layer(left, "2", solid(W, H, colors[1]), W, H, 0)
    b.set_offsets(W + 2, 0)
    for L in img.get_layers():
        if L.get_name() != "見開き":
            L.set_visible(False)
    save_two(left, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-booknum.png",
             "ページに番号を打ち、見開きに並べる（印刷所の面付けそのものにはならない）",
             "番号を打つ前", "見開きに並べた見本")
    left.delete()
img.delete()
print("GPM-TEST-OK")
