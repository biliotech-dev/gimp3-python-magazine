# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-42 親文字にルビを並べる）。AI のモデルは使わない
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
from gpm_core import rubylay as M
PROC = "plug-in-gpm-rubylay"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("rubylay")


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
    scale = 1 if max(lw, rw) >= 220 else (2 if max(lw, rw) >= 100 else max(4, 360 // max(max(lw, rw), 1)))
    tw, th = lw * scale, lh * scale
    tw2, th2 = rw * scale, rh * scale
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    out_w = max(tw + tw2 + 80, title_w + 180)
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





W, H = 200, 100
img, bg = make_img(W, H, solid(W, H, (250, 248, 242)), "紙")
before = layer_hash(bg)

print("0回目：環境設定と、ルビ用の紙の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：ルビを親文字と同じ高さに重ねた")
pairs = M.parse_pairs("写真|しゃしん、手元|てもと")
naive = M.naive_overlap(pairs, 16, 40, 24)
print(f"    親文字とルビの y：{naive[0].y} と {naive[1].y}")
check(naive[0].y == naive[1].y, "失敗の見本では、ルビが親文字と同じ高さに重なっている")

print("失敗 2：読みを自動で引く辞書を使おうとした")
try:
    M.refuse_dict()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("pykakasi" in msg, "辞書ライブラリは使わないと断った")

print("失敗 3：親文字が空の組")
try:
    M.parse_pairs("|しゃしん")
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("親文字が空" in msg, "親文字が空の組を断った")

print("1回目：見るだけ")
st, n, lines = run(img, [bg], pairs_text="写真|しゃしん、手元|てもと", base_size=24, start_x=16, start_y=40, mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(bg) == before and len(img.get_layers()) == 1
      and "ルビあり 2" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに並べる")
st, n, lines = run(img, [bg], pairs_text="写真|しゃしん、手元|てもと", base_size=24, start_x=16, start_y=40, mode="apply")
show(lines)
grp = next(L for L in img.get_layers() if L.get_name() == "ルビ付き")
children = list(grp.get_children())
base0 = next(c for c in children if c.get_text() == "写真")
ruby0 = next(c for c in children if c.get_text() == "しゃしん")
print(f"    並べたレイヤー数：{len(children)}")
print(f"    親文字とルビの y：{base0.get_offsets()[2]} と {ruby0.get_offsets()[2]}")
check(st == OK and layer_hash(bg) == before and len(children) == 4
      and ruby0.get_offsets()[2] < base0.get_offsets()[2],
      "親文字の上にルビを並べ、元の紙は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [bg], pairs_text="写真|しゃしん、手元|てもと", base_size=24, start_x=16, start_y=40, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "rubylay.png").is_file()
      and (dst / "rubylay.png").read_bytes().startswith(b"\x89PNG") and layer_hash(bg) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [bg], pairs_text="写真|しゃしん、手元|てもと", base_size=24, start_x=16, start_y=40, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [bg], pairs_text="", base_size=24, start_x=16, start_y=40, mode="preview")
print(f"    組が空： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [bg], pairs_text="|しゃしん", base_size=24, start_x=16, start_y=40, mode="preview")
print(f"    親文字なし： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(bg) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    left, _ = make_img(W, H, solid(W, H, (250, 248, 242)), "左")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for txt, sz, x, y in (("写真手元", 24.0, 16, 40), ("しゃしんてもと", 12.0, 16, 40)):
        tl = Gimp.TextLayer.new(left, txt, font, sz, Gimp.Unit.pixel())
        left.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(x, y)
    save_two(left, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-rubylay.png",
             "親文字にルビを並べる（読みは自動では引かない）",
             "重なった失敗例", "ルビを上へ並べた見本")
    left.delete()
img.delete()
print("GPM-TEST-OK")
