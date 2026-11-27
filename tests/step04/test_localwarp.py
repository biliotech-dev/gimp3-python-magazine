# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-11 選んだ点を動かしてゆがめる）。AI のモデルは使わない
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
from gpm_core import localwarp as W
PROC = "plug-in-gpm-localwarp"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("localwarp")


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



Wimg, Himg = 80, 60
data = solid(Wimg, Himg, (80, 80, 80))
# 肌色の楕円に近い塊、額の白いハイライト、左の目、右の目
data = blit(data, Wimg, Himg, 24, 10, 32, 36, (220, 180, 160))
data = blit(data, Wimg, Himg, 38, 16, 6, 5, (255, 255, 255))  # 額（失敗で選ばれる）
data = blit(data, Wimg, Himg, 28, 26, 6, 5, (20, 20, 20))     # 左の目
data = blit(data, Wimg, Himg, 48, 26, 6, 5, (20, 20, 20))     # 右の目
img, layer = make_img(Wimg, Himg, data)
before = layer_hash(layer)
eye = (31, 28)   # 左の目の中

print("0回目：環境設定と、点を指定してゆがめる見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：いちばん明るいところを、顔の中心だと思った")
bx, by = W.naive_brightest(data, Wimg, Himg)
print(f"    いちばん明るい位置：{bx},{by}（額のハイライト）")
wrong = W.local_move(data, Wimg, Himg, bx, by, 8, 0, 12)
good = W.local_move(data, Wimg, Himg, eye[0], eye[1], 8, 0, 12)
print(f"    額を動かすと先の明るさ：{list(wrong[((by)*Wimg+(bx+8))*4:((by)*Wimg+(bx+8))*4+3])}、目を動かすと先の明るさ：{list(good[(28*Wimg+39)*4:(28*Wimg+39)*4+3])}")
check(18 <= bx < 44 and 16 <= by < 21 and good[(28 * Wimg + 39) * 4] < 80,
      "明るい点は額にあり、目を指定すると暗い色が右へ移る")

print("失敗 2：顔を探すモデルを、その場で取ろうとした")
try:
    W.refuse_real_model("https://example.com/mediapipe.onnx")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    W.refuse_real_model(None)
    env_refused = False
    env_msg = ""
except Exception as e:
    env_refused = True
    env_msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {msg}")
print(f"    {env_msg}")
check(refused and "モデル" in msg and env_refused and "GPM_AI_ALLOW_REAL_CALLS" in env_msg,
      "モデルの URL も、本物の呼び出しを許す変数も、取らずに断った")

print("失敗 3：動かす距離 0 のままゆがめようとした")
try:
    W.local_move(data, Wimg, Himg, eye[0], eye[1], 0, 0, 12)
    zref = False
    zmsg = ""
except W.WarpPtsError as e:
    zref = True
    zmsg = str(e)
print(f"    {zmsg}")
check(zref and "0" in zmsg, "動かす距離が 0 だと断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], center_x=eye[0], center_y=eye[1], offset_x=8, offset_y=0, radius=12)
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and any("指定した中心" in l for l in lines) and W.NOTE in lines,
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーにゆがめる")
st, n, lines = run(img, [layer], center_x=eye[0], center_y=eye[1], offset_x=8, offset_y=0, radius=12, mode="apply")
show(lines)
warped = next(l for l in img.get_layers() if l.get_name() == "ゆがめたところ")
print(f"    動かした先：{layer_px(warped, 39, 28)}")
check(st == OK and layer_hash(layer) == before and layer_px(warped, 39, 28)[0] < 80,
      "指定した目の色が右へ移り、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer], center_x=eye[0], center_y=eye[1], offset_x=8, offset_y=0, radius=12, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "warped.png").is_file()
      and (dst / "warped.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], center_x=200, center_y=10, offset_x=8, offset_y=0, radius=12, mode="apply")
print(f"    中心が画像の外： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], center_x=eye[0], center_y=eye[1], offset_x=8, offset_y=0, radius=12, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], center_x=eye[0], center_y=eye[1], offset_x=8, offset_y=0, radius=12)
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-localwarp.png",
              "選んだ点を動かしてゆがめる（顔を探すモデルは使わない）",
              "左の目を右へ動かした見本")
img.delete()
print("GPM-TEST-OK")
