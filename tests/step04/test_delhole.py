# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-7 選んだところを消して塗る）。AI のモデルは使わない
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
PROC = "plug-in-gpm-delhole"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("delhole")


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
data = solid(W, H, (210, 210, 210))
data = blit(data, W, H, 38, 22, 16, 12, (40, 40, 40))   # 影（自動では選ばれない）
data = blit(data, W, H, 20, 16, 22, 18, (40, 80, 200))  # 物
img, layer = make_img(W, H, data)
before = layer_hash(layer)
obj = (20, 16, 22, 18)

print("0回目：環境設定と、青い物の横に影がある見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：物だけを消して、横の影を残した")
# プラグインを物だけに適用すると、影は残る（あとで 2 回目と 3 回目で確かめる）
print("    影は物の右にある。物だけを選ぶと、影は選択範囲に入らない")
check(layer_px(layer, 44, 26)[:3] == [40, 40, 40] and layer_px(layer, 30, 24)[:3] == [40, 80, 200],
      "見本は、青い物の右に暗い影がある")

print("失敗 2：影を自動で探すモデルを、その場で取ろうとした")
try:
    HF.refuse_real_model("https://example.com/shadow.onnx")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
check(refused and "モデル" in msg, "影のモデルの URL を渡しても、取らずに断った")

print("失敗 3：関連するものも消える、と約束しようとした")
print("    このツールは、影や反射を自動では探さない")
check("影" in Path(os.environ["GPM_REPO"], "code/step04/gpm-delhole/gpm-delhole.py").read_text(encoding="utf-8"),
      "プラグインの説明に、影は自動では探さないと書いてある")

print("1回目：見るだけ（物だけを選ぶ）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *obj)
st, n, lines = run(img, [layer])
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and any("影や反射は自動では探していません" in l for l in lines)
      and HF.NOTE in lines, "見るだけでは画素を変えず、影を探さないことを書いた")

print("2回目：物だけを消して塗る（影は残る）")
st, n, lines = run(img, [layer], mode="apply")
show(lines)
filled = next(l for l in img.get_layers() if l.get_name() == "消して塗ったところ")
hole = layer_px(filled, 30, 24)
# 見えている合成：穴は明るい地、影の位置は元の暗い色
vis = Gimp.Layer.new_from_visible(img, img, "見えている状態")
# new_from_visible into same image may need insert; read via hash path
# 元のレイヤーの影はそのまま
sh = layer_px(layer, 44, 26)
print(f"    塗った穴：{hole}、元の影：{sh}")
check(st == OK and hole[3] == 255 and hole[0] > 180 and sh == [40, 40, 40, 255]
      and layer_hash(layer) == before, "穴は地の色になり、横の影は残り、元の画素は変わっていない")
img.remove_layer(filled)

print("3回目：選択を広げて影ごと塗り、書き出す")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *obj)
st, n, lines = run(img, [layer], grow=12, mode="apply")
show(lines)
filled = next(l for l in img.get_layers() if l.get_name() == "消して塗ったところ")
# 広げた塗りのレイヤーは、影の位置も不透明の明るい色
pxs = layer_px(filled, 44, 26)
print(f"    広げたあとの影の位置：{pxs}")
check(st == OK and pxs[3] == 255 and pxs[0] > 180 and layer_hash(layer) == before
      and any("12 画素広げて" in l for l in lines),
      "選択を広げると影の位置も地の色になり、元の画素は変わっていない")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *obj)
st, n, lines = run(img, [layer], grow=12, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "delete-fill.png").is_file()
      and (dst / "delete-fill.png").read_bytes().startswith(b"\x89PNG"),
      "PNG を書いた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
Gimp.Selection.none(img)
st, n, lines = run(img, [layer], mode="apply")
print(f"    選択範囲がない： {lines[0]}")
res.append(st != OK)
img.select_rectangle(Gimp.ChannelOps.REPLACE, *obj)
st, n, lines = run(img, [layer], grow=30, mode="preview")
print(f"    広げる幅が範囲外： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 物だけ塗った状態の見本（影が残る）を見せるため、広げたレイヤーを外し、grow=0 で足す
    for l in list(img.get_layers()):
        if l.get_name() == "消して塗ったところ":
            img.remove_layer(l)
    img.select_rectangle(Gimp.ChannelOps.REPLACE, *obj)
    run(img, [layer], grow=0, mode="apply")
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-delhole.png",
              "選んだところを消して塗る（影は自動では探さない）",
              "物だけ塗った見本（右の影は残る）")
img.delete()
print("GPM-TEST-OK")
