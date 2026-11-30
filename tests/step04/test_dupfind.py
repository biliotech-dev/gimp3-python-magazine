# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-32 同じ画素の画像を探す）。AI のモデルは使わない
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
from gpm_core import dupfind as M
PROC = "plug-in-gpm-dupfind"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("dupfind")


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



from gpm_core import pngio

def write_png(path, data, w, h):
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    path.write_bytes(pngio.write(w, h, 4, rows))

# 見本のキャンバス（左に 3 つの色面を置く用）
W, H = 60, 20
canvas = solid(W, H, (245, 245, 240))
canvas = blit(canvas, W, H, 2, 2, 16, 16, (200, 40, 40))
canvas = blit(canvas, W, H, 22, 2, 16, 16, (200, 40, 40))
canvas = blit(canvas, W, H, 42, 2, 16, 16, (40, 80, 200))
img, layer = make_img(W, H, canvas, "見本")
before = layer_hash(layer)
write_png(src / "one.png", solid(8, 8, (200, 40, 40)), 8, 8)
write_png(src / "two.png", solid(8, 8, (200, 40, 40)), 8, 8)
write_png(src / "other.png", solid(8, 8, (40, 80, 200)), 8, 8)

print("0回目：環境設定と、同じ赤い PNG が 2 つと、青い PNG が 1 つのフォルダ")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：中身を見ず、名前だけで同じとみなした")
naive = M.naive_by_name(["a/x.png", "b/x.png", "c/y.png"])
print(f"    名前だけの組：{naive[0][0]} と {naive[0][1]}")
check(naive == [["a/x.png", "b/x.png"]], "失敗の見本では、同じ名前だけを組にした")

print("失敗 2：似ているかを出すツールを使おうとした")
try:
    M.refuse_lib()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("imagehash" in msg, "似ているかを出すツールは使わずに断った")

print("失敗 3：フォルダの直下に PNG がない")
empty = src / "empty"
empty.mkdir()
try:
    M.scan(empty)
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("PNG がありません" in msg, "空のフォルダは断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], search_folder=src, mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and "1 組" in "".join(lines),
      "見るだけでは、画素もファイルも変えず、目安だけを出した")

print("2回目：一覧を書き出す")
st, n, lines = run(img, [layer], search_folder=src, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
txt = (dst / "dup-find.csv").read_text(encoding="utf-8-sig")
print(f"    表：{txt.splitlines()[1] if len(txt.splitlines())>1 else txt[:40]}")
check(st == OK and n == 1 and "one.png" in txt and "同じ画素" in txt and layer_hash(layer) == before,
      "CSV を書き、元の画素は変わっていない")

print("3回目：もう一度書き出す（上書きしない）")
st, n, lines = run(img, [layer], search_folder=src, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
names = sorted(p.name for p in dst.iterdir() if p.suffix == ".csv")
check(st == OK and n == 1 and len(names) >= 2 and layer_hash(layer) == before,
      "別の名前で CSV を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], search_folder=src, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], mode="preview")
print(f"    フォルダを選んでいない： {lines[0]}")
res.append(st != OK)
link = src / "linkdir"
if not link.exists():
    link.symlink_to(src)
st, n, lines = run(img, [layer], search_folder=link, mode="preview")
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-dupfind.png",
              "同じ画素の画像を探す（似ているかのモデルは使わない）",
              "同じ赤い 2 つと、違う青 1 つ")
img.delete()
print("GPM-TEST-OK")
