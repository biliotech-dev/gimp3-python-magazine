# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-10 文章では塗らない）。AI のモデルは使わない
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
PROC = "plug-in-gpm-genedit"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("genedit")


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


from gpm_core import genedit as G
W, H = 80, 60
data = solid(W, H, (200, 200, 200))
data = blit(data, W, H, 20, 16, 30, 22, (80, 80, 80))
img, layer = make_img(W, H, data)
before = layer_hash(layer)
box = (20, 16, 30, 22)

print("0回目：環境設定と、文章では塗らない見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：画像を、生成の API へ送ろうとした")
sent = []
G.naive_would_send("https://example.com/v1/images/generations", sent)
print(f"    送ろうとした場所：{sent[0]}")
check("example.com" in sent[0], "失敗の見本では、送り先の URL が残っていた（実際には送っていない）")

print("失敗 2：API キーを、プラグインに書こうとした")
src_text = Path(os.environ["GPM_REPO"], "code/step04/gpm-genedit/gpm-genedit.py").read_text(encoding="utf-8")
core_text = Path(os.environ["GPM_REPO"], "core/gpm_core/genedit.py").read_text(encoding="utf-8")
print("    このツールは、キーを読まない。置く場所もない")
check("sk-" not in src_text and "api_key" not in src_text.lower() and "API_KEY" not in src_text + core_text
      and "get_secret" not in src_text and "get_secret" not in core_text,
      "プラグインと部品に、キーを読む処理も、キーそのものもない")

print("失敗 3：生成のモデルを、その場で取ろうとした")
try:
    G.refuse_generate(url="https://example.com/sd.onnx", prompt="空を広げて")
    refused = False
    msg = ""
except Exception as e:
    refused = True
    msg = str(e)
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    G.refuse_generate(prompt="短い")
    env_refused = False
    env_msg = ""
except Exception as e:
    env_refused = True
    env_msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {msg}")
print(f"    {env_msg}")
check(refused and ("モデル" in msg or "文章から" in msg)
      and env_refused and ("GPM_AI_ALLOW_REAL_CALLS" in env_msg or "作りません" in env_msg),
      "モデルの URL も、本物の呼び出しを許す変数も、取らずに断った")

print("1回目：見るだけ（送らない）")
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
nlay = len(img.get_layers())
st, n, lines = run(img, [layer], prompt="空に雲を足して")
show(lines)
check(st == OK and n == 0 and len(img.get_layers()) == nlay and layer_hash(layer) == before
      and any("送りません" in l for l in lines) and G.NOTE in lines,
      "見るだけでは、送らず、画素も変えず、大きさの目安と断りだけを出した")

print("2回目：塗ることも、書き出すことも断る")
st1, n1, lines1 = run(img, [layer], prompt="空に雲を足して", mode="apply")
st2, n2, lines2 = run(img, [layer], prompt="空に雲を足して", mode="write")
print(f"    新しいレイヤーに塗る： {lines1[0]}")
print(f"    書き出す： {lines2[0]}")
check(st1 != OK and st2 != OK and layer_hash(layer) == before and len(img.get_layers()) == nlay
      and ("送り" in lines1[0] or "作りません" in lines1[0]),
      "塗ることも書き出すことも断り、画素もレイヤーも変わっていない")

print("3回目：長い文章")
# 変数 GPM_AI_ALLOW_REAL_CALLS は、失敗 3 で同じプロセスの関数として確かめた
#（プラグイン側のインタープリタには、途中からの変更が見えないことがある）
long = "あ" * (G.MAX_PROMPT + 1)
st, n, lines = run(img, [layer], prompt=long)
print(f"    長すぎる文章： {lines[0]}")
check(st != OK and "長すぎ" in lines[0] and layer_hash(layer) == before,
      "長すぎる文章でも断り、画素は変わっていない")

print("4回目：ほかの断る場面")
res = []
Gimp.Selection.none(img)
st, n, lines = run(img, [layer], prompt="x")
print(f"    選択範囲がない： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
st, n, lines = run(img, [group], prompt="x")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 2 and layer_hash(layer) == before, "2 つとも断り、画素は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    # 見るだけなので、元の絵を 2 枚並べ、断りを表す見出しにする
    img.select_rectangle(Gimp.ChannelOps.REPLACE, *box)
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-genedit.png",
              "文章では塗らない（モデルも API も使わない）",
              "このツールは画像を作らない（元の絵のまま）")
img.delete()
print("GPM-TEST-OK")
