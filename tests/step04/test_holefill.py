# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-6 周りから塗る）。AI のモデルは使わない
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
PROC = "plug-in-gpm-holefill"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("holefill")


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
data = bytearray(W * H * 4)
for y in range(H):
    rgb = (40, 80, 200) if (y // 10) % 2 == 0 else (40, 160, 70)
    for x in range(W):
        i = (y * W + x) * 4
        data[i:i + 4] = bytes((*rgb, 255))
data = blit(bytes(data), W, H, 26, 16, 28, 20, (200, 40, 40))
img, layer = make_img(W, H, data)
before = layer_hash(layer)
box = (26, 16, 28, 20)

print("0回目：環境設定と、帯の上に赤い四角がある見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：穴の中の色の平均で塗りつぶした")
mask = bytearray(W * H)
for yy in range(16, 36):
    for xx in range(26, 54):
        mask[yy * W + xx] = 255
mask = bytes(mask)
bad = HF.naive_mean_fill(data, mask, W, H)
good = HF.nearest_fill(data, mask, W, H)
br, bg, bb, ba = bad[(24 * W + 40) * 4:(24 * W + 40) * 4 + 4]
gr, gg, gb, ga = good[(24 * W + 40) * 4:(24 * W + 40) * 4 + 4]
print(f"    平均の色：{br},{bg},{bb}、周りからコピー：{gr},{gg},{gb}")
check(br > 140 and gr < 80, "平均だと赤い物の色が残り、周りからコピーすると帯の色になる")

print("失敗 2：塗りつぶしのモデルを、その場で取ろうとした")
try:
    HF.refuse_real_model("https://example.com/lama.onnx")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    HF.refuse_real_model(None)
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

print("失敗 3：画像の全部を選択して塗ろうとした")
# 関数で確かめる（プラグインは選択範囲の全部で断る）
try:
    HF.nearest_fill(data, bytes([255]) * (W * H), W, H)
    all_refused = False
    all_msg = ""
except HF.HoleError as e:
    all_refused = True
    all_msg = str(e)
print(f"    {all_msg}")
check(all_refused and "全部" in all_msg, "全部が選択範囲では、周りから塗れないと断った")

print("1回目：見るだけ")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
nlay = len(img.get_layers())
st, n, lines = run(img, [layer])
show(lines)
check(st == OK and n == 0 and len(img.get_layers()) == nlay and layer_hash(layer) == before
      and any(l.startswith("周りから塗る") for l in lines) and HF.NOTE in lines,
      "見るだけでは、レイヤーも画素も変えず、塗る画素の目安だけを出した")

print("2回目：新しいレイヤーに塗る")
st, n, lines = run(img, [layer], mode="apply")
show(lines)
names = [l.get_name() for l in img.get_layers()]
filled = next(l for l in img.get_layers() if l.get_name() == "周りから塗ったところ")
px = layer_px(filled, 28, 24)
print(f"    レイヤー：{'・'.join(names)}、塗ったところの色：{px}")
check(st == OK and "周りから塗ったところ" in names and layer_hash(layer) == before
      and px[3] == 255 and px[0] < 80 and px[2] > 140,
      "新しいレイヤーの穴は帯の色になり、元の画素は変わっていない")

print("3回目：塗った画素を書き出す")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
st, n, lines = run(img, [layer], mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
msk = dst / "hole-fill.png"
h0 = hashlib.sha256(msk.read_bytes()).hexdigest() if msk.is_file() else ""
run(img, [layer], mode="write", output_folder=dst)
check(st == OK and n == 1 and msk.is_file() and msk.read_bytes().startswith(b"\x89PNG")
      and (dst / "hole-fill (2).png").is_file() and hashlib.sha256(msk.read_bytes()).hexdigest() == h0
      and layer_hash(layer) == before,
      "PNG を書き、上書きせず、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
Gimp.Selection.none(img)
st, n, lines = run(img, [layer], mode="apply")
print(f"    選択範囲がない： {lines[0]}")
res.append(st != OK)
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
st, n, lines = run(img, [layer], mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
img.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, W, H)
st, n, lines = run(img, [layer], mode="apply")
print(f"    全部を選択： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
st, n, lines = run(img, [group], mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 4 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "4 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
    # 見本用に、塗りレイヤーだけ残す
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-holefill.png",
              "周りから塗る（帯の色をコピー・AI のモデルは使わない）",
              "新しいレイヤーで穴を塗った見本")
img.delete()
print("GPM-TEST-OK")
