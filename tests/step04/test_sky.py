# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-3 空を選ぶ）。AI のモデルは使わない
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
from gpm_core import gimp_io, selectai as S, pngio
PROC = "plug-in-gpm-sky"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("sky")
NOTE = S.NOTE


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


def solid(w, h, rgb):
    r, g, b = rgb
    return bytes([r, g, b, 255] * (w * h))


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


def sel_val(img, x, y):
    return Gimp.Selection.value(img, x, y)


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


def save_pair(img, layer, path, title, right_caption="選択を重ねた見本"):
    W, H = layer.get_width(), layer.get_height()
    scale = max(4, 400 // max(W, 1))
    tw, th = W * scale, H * scale
    left = layer_image(layer)
    work = img.duplicate()
    _ok, nonempty, *_rest = Gimp.Selection.bounds(work)
    if nonempty:
        ow, oh = work.get_width(), work.get_height()
        ov = Gimp.Layer.new(work, "印", ow, oh, Gimp.ImageType.RGBA_IMAGE, 50, Gimp.LayerMode.NORMAL)
        work.insert_layer(ov, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new("#E53935"))
            ov.edit_fill(Gimp.FillType.FOREGROUND)
        finally:
            Gimp.context_pop()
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
data = solid(W, H, (40, 120, 40))
data = blit(data, W, H, 0, 0, 80, 28, (160, 190, 230))
data = blit(data, W, H, 20, 40, 20, 15, (80, 110, 230))
img, layer = make_img(W, H, data)
before = layer_hash(layer)
orange = src / "空の見本.png"
rows = [bytes([255, 120, 0]) * W for _ in range(H)]
orange.write_bytes(pngio.write(W, H, 3, rows))
link = src / "link-sky.png"
link.symlink_to(orange)

print("0回目：環境設定と、空と青い服の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：空らしい色を、場所に関係なく全部残した")
naive = S.naive_sky_mask(data, W, H)
good = S.sky_mask(data, W, H)
print(f"    色だけの空：上 {naive[5 * W + 10]}・服 {naive[47 * W + 30]}、上からつないだあと：上 {good[5 * W + 10]}・服 {good[47 * W + 30]}")
check(naive[47 * W + 30] == 255 and good[47 * W + 30] == 0 and good[5 * W + 10] == 255,
      "色だけだと下の青い服も残り、上からつなぐと服は残らない")

print("失敗 2：空のモデルを、その場で取ろうとした")
try:
    S.refuse_real_model("https://example.com/sky.onnx")
    refused = False
    msg = ""
except S.SelectError as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    S.refuse_real_model(None)
    env_refused = False
    env_msg = ""
except S.SelectError as e:
    env_refused = True
    env_msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {env_msg}")
check(refused and "モデル" in msg and env_refused and "GPM_AI_ALLOW_REAL_CALLS" in env_msg,
      "モデルの URL も、本物の呼び出しを許す変数も、取らずに断った")

print("失敗 3：ネットの場所の画像で、空を置き換えようとした")
try:
    S.check_local_file("https://example.com/sky.jpg", "空の画像")
    refused = False
    msg = ""
except S.SelectError as e:
    refused = True
    msg = str(e)
print(f"    {msg}")
check(refused and "ネット" in msg, "ネットの場所からは、空の画像を取らずに断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer])
show(lines)
_, nonempty, *_rest = Gimp.Selection.bounds(img)
check(st == OK and n == 0 and not nonempty and layer_hash(layer) == before
      and any(l.startswith("空を選ぶ") for l in lines) and NOTE in lines,
      "見るだけでは、選択範囲も画素も変えず、残る画素の目安だけを出した")

print("2回目：選択範囲にする")
st, n, lines = run(img, [layer], mode="apply")
show(lines)
print(f"    上の空：{sel_val(img, 10, 5)}、下の服：{sel_val(img, 30, 47)}、地面：{sel_val(img, 10, 50)}")
check(st == OK and sel_val(img, 10, 5) > 200 and sel_val(img, 30, 47) < 40 and sel_val(img, 10, 50) < 40
      and layer_hash(layer) == before, "上の空は残り、服と地面は残らず、画素は変わっていない")

print("3回目：手元の画像で置き換える")
st, n, lines = run(img, [layer], mode="replace", sky_file=orange)
show(lines)
layers = list(img.get_layers())
names = [l.get_name() for l in layers]
sky_layer = next(l for l in layers if l.get_name() == "空（置き換え）")
mask = sky_layer.get_mask()
mv = bytes(mask.get_buffer().get(Gegl.Rectangle.new(0, 0, W, H), 1.0, "Y u8", Gegl.AbyssPolicy.NONE))
print(f"    レイヤー：{'・'.join(names)}、マスク 空 {mv[5 * W + 10]}・服 {mv[47 * W + 30]}")
check(st == OK and "空（置き換え）" in names and layer_hash(layer) == before
      and mv[5 * W + 10] == 255 and mv[47 * W + 30] == 0
      and any("権利" in l for l in lines),
      "新しいレイヤーのマスクは空だけ白く、元の画素は変わっていない")

print("4回目：断る場面")
n_layers = len(img.get_layers())
notimg = src / "not-an-image.txt"
notimg.write_text("これは画像ではありません", encoding="utf-8")
res = []
for label, props in (("置き換える画像を選ばない", {"mode": "replace"}),
                     ("リンクの画像", {"mode": "replace", "sky_file": link}),
                     ("画像ではないファイル", {"mode": "replace", "sky_file": notimg})):
    st, n, lines = run(img, [layer], **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(res) == 3 and len(img.get_layers()) == n_layers and layer_hash(layer) == before,
      "3 つとも断り、レイヤーも画素も増えていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    Gimp.Selection.none(img)
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-sky.png",
              "空を選ぶ（上からつなぐ・AI のモデルは使わない）",
              "手元の橙色の見本で空を置き換えたあと")
img.delete()
print("GPM-TEST-OK")
