# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-2 物体を囲んで選ぶ）。AI のモデルは使わない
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
PROC = "plug-in-gpm-objselect"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("objselect")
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


def save_pair(img, layer, path, title, right_caption="選択を重ねた見本", mark_color="#00E5FF"):
    W, H = layer.get_width(), layer.get_height()
    scale = max(4, 400 // max(W, 1))
    tw, th = W * scale, H * scale
    left = layer_image(layer)
    work = img.duplicate()
    _ok, nonempty, *_rest = Gimp.Selection.bounds(work)
    if nonempty:
        ow, oh = work.get_width(), work.get_height()
        ov = Gimp.Layer.new(work, "印", ow, oh, Gimp.ImageType.RGBA_IMAGE, 80, Gimp.LayerMode.NORMAL)
        work.insert_layer(ov, None, 0)
        Gimp.context_push()
        try:
            Gimp.context_set_foreground(Gegl.Color.new(mark_color))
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
data = blit(solid(W, H, (200, 200, 200)), W, H, 20, 15, 30, 25, (200, 30, 30))
img, layer = make_img(W, H, data)
before = layer_hash(layer)

print("0回目：環境設定と、囲みの色が違う見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：囲んだ四角を、そのまま選択範囲にした")
img.select_rectangle(Gimp.ChannelOps.REPLACE, 16, 12, 38, 32)
naive = S.naive_box_mask(W, H, (16, 12, 38, 32))
good = S.box_object_mask(data, W, H, (16, 12, 38, 32))
print(f"    四角のまま：{S.counts(naive, W, H)[0]} 画素、色で分けたあと：{S.counts(good, W, H)[0]} 画素")
check(naive[12 * W + 16] == 255 and good[12 * W + 16] < 40 and S.counts(naive, W, H)[0] > S.counts(good, W, H)[0],
      "四角のすみ（背景）は、色で分けると残らない")

print("失敗 2：クリックした 1 画素だけを選択した")
n1, _ = S.counts(S.naive_click_mask(W, H, 35, 27), W, H)
n2, _ = S.counts(S.click_object_mask(data, W, H, 35, 27), W, H)
print(f"    1 画素のまま：{n1}、色で広げたあと：{n2}")
check(n1 == 1 and n2 > 100, "クリックは 1 画素のままでは足りず、同じ色のつながりまで広がる")

print("失敗 3：ネットのモデルをその場で取ろうとした")
try:
    S.refuse_real_model("https://example.com/sam.onnx")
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

print("1回目：見るだけ（囲む）")
st, n, lines = run(img, [layer], method="box")
show(lines)
_, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
check(st == OK and n == 0 and nonempty and (x1, y1, x2 - x1, y2 - y1) == (16, 12, 38, 32)
      and layer_hash(layer) == before and any("囲んで選ぶ" in l for l in lines) and NOTE in lines,
      "見るだけでは、選択範囲も画素も変えず、残る画素の目安だけを出した")

print("2回目：選択範囲にする（囲む）")
st, n, lines = run(img, [layer], method="box", mode="apply")
show(lines)
print(f"    赤い物の中：{sel_val(img, 35, 27)}、四角のすみ（背景）：{sel_val(img, 16, 12)}")
check(st == OK and n == 0 and sel_val(img, 35, 27) > 200 and sel_val(img, 16, 12) < 40
      and layer_hash(layer) == before, "物の中は残り、囲みの背景は残らず、画素は変わっていない")

print("3回目：クリックして選び、マスクを書き出す")
Gimp.Selection.none(img)
st, n, lines = run(img, [layer], method="click", click_x=35, click_y=27, mode="apply")
show(lines)
print(f"    赤い物の中：{sel_val(img, 35, 27)}、離れた背景：{sel_val(img, 5, 5)}")
check(st == OK and sel_val(img, 35, 27) > 200 and sel_val(img, 5, 5) < 40 and layer_hash(layer) == before,
      "クリックから同じ色のつながりだけが残り、画素は変わっていない")
st, n, lines = run(img, [layer], method="click", click_x=35, click_y=27, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
msk = dst / "object-mask.png"
h0 = hashlib.sha256(msk.read_bytes()).hexdigest() if msk.is_file() else ""
st2, n2, lines2 = run(img, [layer], method="click", click_x=35, click_y=27, mode="write", output_folder=dst)
check(st == OK and n == 1 and msk.is_file() and msk.read_bytes().startswith(b"\x89PNG")
      and (dst / "object-mask (2).png").is_file() and hashlib.sha256(msk.read_bytes()).hexdigest() == h0
      and layer_hash(layer) == before,
      "マスクの PNG を書き、上書きせず、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
res = []
for label, image, draws, props in (
        ("保存先を選ばずに書き出す", img, [layer], {"method": "click", "click_x": 35, "click_y": 27, "mode": "write"}),
        ("クリックが画像の外", img, [layer], {"method": "click", "click_x": 800, "click_y": 10, "mode": "apply"}),
        ("囲むのに選択範囲がない", img, [layer], {"method": "box", "mode": "apply"}),
        ("グループのレイヤー", img, [group], {"method": "click", "click_x": 35, "click_y": 27})):
    Gimp.Selection.none(img)
    st, n, lines = run(image, draws, **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 4 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "4 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    img.select_rectangle(Gimp.ChannelOps.REPLACE, 16, 12, 38, 32)
    run(img, [layer], method="box", mode="apply")
    save_pair(img, layer, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-objselect.png",
              "囲んで選ぶ（色の違い・AI のモデルは使わない）")
img.delete()
print("GPM-TEST-OK")
