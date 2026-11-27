# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-37 書類の写真の影をならして白くする）。AI のモデルは使わない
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
from gpm_core import docwhite as M
PROC = "plug-in-gpm-docwhite"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("docwhite")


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



W, H = 48, 32
data = solid(W, H, (235, 235, 230))
# 左から右へ、影を段階的にかける
for x in range(0, 24):
    shade = 90 + x * 5
    shade = min(200, shade)
    data = blit(data, W, H, x, 0, 1, H, (shade, shade, shade - 4 if shade >= 4 else 0))
# 文字に見立てた暗い塊を左右へ
data = blit(data, W, H, 6, 8, 4, 10, (25, 25, 25))
data = blit(data, W, H, 14, 10, 3, 8, (25, 25, 25))
data = blit(data, W, H, 30, 8, 4, 10, (25, 25, 25))
data = blit(data, W, H, 38, 10, 3, 8, (25, 25, 25))
img, layer = make_img(W, H, data, "書類")
before = layer_hash(layer)

print("0回目：環境設定と、影のある書類の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：影をならさず、明るさだけで白と黒に分けた")
naive = M.naive_threshold(data, W, H, 128)
# 左の紙（暗い）は黒、右の紙は白になりやすい
print(f"    左の紙：{list(naive[0:4])}")
print(f"    右の紙：{list(naive[(30) * 4:30 * 4 + 4])}")
check(list(naive[0:4])[:3] == [0, 0, 0] and list(naive[30 * 4:30 * 4 + 4])[:3] == [255, 255, 255],
      "失敗の見本では、暗い側の紙まで黒になった")

print("失敗 2：スキャンアプリにしようとした")
try:
    M.refuse_scan()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("スキャンアプリではありません" in msg, "スキャンアプリではないと断った")

print("失敗 3：不透明な画素がない")
try:
    M.flatten(solid(W, H, (0, 0, 0), 0), W, H)
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("不透明な画素がありません" in msg, "透明な絵のときは断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], radius=0, mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and "紙に近づいた画素" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに白くする")
st, n, lines = run(img, [layer], radius=0, mode="apply")
show(lines)
white = next(L for L in img.get_layers() if L.get_name() == "白くしたところ")
left_paper = layer_px(white, 2, 2)
right_paper = layer_px(white, 44, 2)
ink = layer_px(white, 7, 12)
print(f"    左の紙：{left_paper}")
print(f"    右の紙：{right_paper}")
print(f"    文字の画素：{ink}")
check(st == OK and layer_hash(layer) == before and left_paper[0] >= 200 and right_paper[0] >= 200 and ink[0] < 80,
      "影をならして白くし、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer], radius=0, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "docwhite.png").is_file()
      and (dst / "docwhite.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], radius=0, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], radius=0, mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
empty, el = make_img(W, H, solid(W, H, (0, 0, 0), 0), "透明")
st, n, lines = run(empty, [el], radius=0, mode="apply")
print(f"    透明な絵： {lines[0]}")
res.append(st != OK)
empty.delete()
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    layer.set_visible(False)
    save_two(make_img(W, H, data, "元")[0], img,
             Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-docwhite.png",
             "書類の写真の影をならして白くする（四隅は自動では探さない）",
             "影のある書類", "白くした見本")
    layer.set_visible(True)
img.delete()
print("GPM-TEST-OK")
