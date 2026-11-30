# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-9 小さな汚れを塗る）。AI のモデルは使わない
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
from gpm_core import gimp_io, holefill as HF
PROC = "plug-in-gpm-spotfill"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("spotfill")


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


def save_pair(img, layer, path, title, right_caption="塗ったあとの見本"):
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
data = solid(W, H, (200, 200, 200))
data = blit(data, W, H, 36, 26, 6, 6, (180, 40, 40))  # 小さな汚れ
img, layer = make_img(W, H, data)
before = layer_hash(layer)
spot = (36, 26, 6, 6)

print("0回目：環境設定と、小さな赤い汚れの見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：新しいブラシ型のツールを足そうとした")
src_text = Path(os.environ["GPM_REPO"], "code/step04/gpm-spotfill/gpm-spotfill.py").read_text(encoding="utf-8")
print("    このツールは、いまの選択範囲に対するコマンドである。新しいブラシは足さない")
check("ブラシ" in src_text and "Gimp.Paint" not in src_text and "brush" not in src_text.lower(),
      "プラグインは新しいブラシを足していない")

print("失敗 2：大きな範囲を、スポットのツールで塗ろうとした")
big = (0, 0, 80, 55)
# check_spot で断る
try:
    HF.check_spot(bytes(255 if 0 <= y < 55 and 0 <= x < 80 else 0 for y in range(H) for x in range(W)))
    big_ok = True
    big_msg = ""
except HF.HoleError as e:
    big_ok = False
    big_msg = str(e)
print(f"    {big_msg}")
check((not big_ok) and "4,000" in big_msg.replace(",", ",") and "周りから塗る" in big_msg,
      "大きな範囲は、スポット向けではないと断った")

print("失敗 3：修復のモデルを、その場で取ろうとした")
try:
    HF.refuse_real_model("https://example.com/spot.onnx")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
check(refused and "モデル" in msg, "モデルの URL を渡しても、取らずに断った")

print("1回目：見るだけ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *spot)
st, n, lines = run(img, [layer])
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and any(l.startswith("小さな汚れを塗る") for l in lines)
      and HF.NOTE in lines, "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに塗る")
st, n, lines = run(img, [layer], mode="apply")
show(lines)
filled = next(l for l in img.get_layers() if l.get_name() == "スポットを塗ったところ")
px = layer_px(filled, 38, 28)
print(f"    塗った汚れの位置：{px}")
check(st == OK and px[3] == 255 and px[0] > 180 and layer_hash(layer) == before,
      "小さな汚れの位置は地の色になり、元の画素は変わっていない")

print("3回目：書き出す")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *spot)
st, n, lines = run(img, [layer], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "spot-fill.png").is_file()
      and (dst / "spot-fill.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
img.select_rectangle(Gimp.ChannelOps.REPLACE, *big)
st, n, lines = run(img, [layer], mode="apply")
print(f"    大きな範囲： {lines[0]}")
res.append(st != OK)
Gimp.Selection.none(img)
st, n, lines = run(img, [layer], mode="apply")
print(f"    選択範囲がない： {lines[0]}")
res.append(st != OK)
img.select_rectangle(Gimp.ChannelOps.REPLACE, *spot)
st, n, lines = run(img, [layer], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-spotfill.png",
              "小さな汚れを周りから塗る（新しいブラシは足さない・AI のモデルは使わない）",
              "汚れを塗った見本")
img.delete()
print("GPM-TEST-OK")
