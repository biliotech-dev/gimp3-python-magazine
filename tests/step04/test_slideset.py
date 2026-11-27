# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-38 画像をスライドの入れ物に入れる）。AI のモデルは使わない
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
from gpm_core import slideset as M
PROC = "plug-in-gpm-slideset"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("slideset")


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





A = solid(20, 14, (200, 50, 50))
B = solid(16, 16, (40, 80, 180))
img, la = make_img(20, 14, A, "1枚目")
# 2 枚目は大きさが違ってもよい。画像を広げて足す
img.resize(20, 16, 0, 0)
lb = add_named_layer(img, "2枚目", B, 16, 16, 1)
before_a, before_b = layer_hash(la), layer_hash(lb)

print("0回目：環境設定と、2 枚の画像の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：スライドの XML を付けず、PNG を ZIP しただけ")
from gpm_core import pngio
rows = [A[y * 20 * 4:(y + 1) * 20 * 4] for y in range(14)]
naive = M.naive_zip([pngio.write(20, 14, 4, rows)])
import zipfile, io
with zipfile.ZipFile(io.BytesIO(naive)) as z:
    names = z.namelist()
print(f"    ZIP の中身：{names}")
check("ppt/presentation.xml" not in names and any(n.endswith(".png") for n in names),
      "失敗の見本では、スライドの XML がない")

print("失敗 2：完成資料にしようとした")
try:
    M.refuse_deck()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("完成資料にはなりません" in msg, "完成資料ではないと断った")

print("失敗 3：外のライブラリを使おうとした")
try:
    M.refuse_lib()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("python-pptx" in msg, "外のライブラリは使わないと断った")

print("1回目：見るだけ")
st, n, lines = run(img, [la, lb], mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(la) == before_a and layer_hash(lb) == before_b
      and "スライド 2 枚" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：書き出す")
st, n, lines = run(img, [la, lb], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
pptx = dst / "slideset.pptx"
ok_pptx = False
if pptx.is_file():
    with zipfile.ZipFile(pptx) as z:
        ok_pptx = "ppt/presentation.xml" in z.namelist() and "ppt/media/image1.png" in z.namelist() and "ppt/media/image2.png" in z.namelist()
        print(f"    スライドの XML：{'あり' if 'ppt/slides/slide2.xml' in z.namelist() else 'なし'}")
check(st == OK and n == 1 and pptx.is_file() and pptx.read_bytes()[:2] == b"PK" and ok_pptx
      and layer_hash(la) == before_a,
      "pptx を書き、元の画素は変わっていない")

print("3回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [la, lb], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
empty, el = make_img(20, 14, A, "グループ用")
group = Gimp.GroupLayer.new(empty, "グループ")
empty.insert_layer(group, None, 0)
# グループだけ残し、通常レイヤーを外す
empty.remove_layer(el)
st, n, lines = run(empty, [group], mode="preview")
print(f"    ふつうのレイヤーがない： {lines[0]}")
res.append(st != OK)
empty.delete()
# 9 枚は上限超え。小さなレイヤーを足すのは重いので、core で直接
try:
    M.build_pptx([(A, 20, 14)] * 9)
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    9 枚： {msg}")
res.append("1〜8" in msg or "8 枚" in msg)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(la) == before_a,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    left, _ = make_img(20, 14, A, "左")
    right, _ = make_img(16, 16, B, "右")
    save_two(left, right, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-slideset.png",
             "画像をスライドの入れ物に入れる（PowerPoint の完成資料にはならない）",
             "1 枚目の画像", "2 枚目の画像")
    left.delete()
    right.delete()
img.delete()
print("GPM-TEST-OK")
