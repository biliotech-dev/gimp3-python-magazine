# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-44 指定した枠に用意した訳文を乗せる）。AI のモデルは使わない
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
from gpm_core import bantext as M
PROC = "plug-in-gpm-bantext"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("bantext")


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





W, H = 180, 90
data = solid(W, H, (40, 80, 170))
# 古い文字に見立てた赤い帯（枠 24,24,132,42 の中）
data = blit(data, W, H, 40, 34, 96, 20, (220, 60, 60))
img, layer = make_img(W, H, data, "バナー")
before = layer_hash(layer)

print("0回目：環境設定と、差し替えるバナーの見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：元の文字の枠を覆わず、透明のまま返した")
naive = M.naive_no_cover(data, W, H, 24, 24, 132, 42)
print(f"    枠の真ん中のアルファ：{naive[(45 * W + 90) * 4 + 3]}")
check(naive[(45 * W + 90) * 4 + 3] == 0, "失敗の見本では、枠を覆わず透明のままになっている")

print("失敗 2：OCR と自動翻訳にしようとした")
try:
    M.refuse_translate()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("OCR・自動翻訳・文字消しモデルは動かしません" in msg, "OCR と自動翻訳ではないと断った")

print("失敗 3：許可の環境変数が立っていても断った")
os.environ["GPM_AI_ALLOW_REAL_CALLS"] = "1"
try:
    try:
        M.refuse_real_model(None)
        msg = ""
    except Exception as e:
        msg = str(e)
finally:
    os.environ.pop("GPM_AI_ALLOW_REAL_CALLS", None)
print(f"    {msg}")
check("GPM_AI_ALLOW_REAL_CALLS" in msg, "環境変数が立っていても断った")

print("1回目：見るだけ")
st, n, lines = run(img, [layer], box_x=24, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(layer) == before and len(img.get_layers()) == 1
      and "(40, 80, 170)" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに乗せる")
st, n, lines = run(img, [layer], box_x=24, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="apply")
show(lines)
grp = next(L for L in img.get_layers() if L.get_name() == "訳文の差し替え")
patch = next(c for c in grp.get_children() if c.get_name() == "枠の覆い")
tl = next(c for c in grp.get_children() if c.get_name() == "訳文")
print(f"    枠の角の色：{layer_px(patch, 25, 25)}")
print(f"    乗せた文字：{tl.get_text()}")
check(st == OK and layer_hash(layer) == before and layer_px(patch, 25, 25) == [40, 80, 170, 255]
      and tl.get_text() == "SALE",
      "覆いと訳文を新しいレイヤーに乗せ、元の画素は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [layer], box_x=24, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "bantext.png").is_file()
      and (dst / "bantext.png").read_bytes().startswith(b"\x89PNG") and layer_hash(layer) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], box_x=24, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], box_x=24, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
st, n, lines = run(img, [layer], box_x=200, box_y=24, box_w=132, box_h=42, translated_text="SALE", mode="preview")
print(f"    枠が画像の外： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    left, _ = make_img(W, H, data, "元")
    save_two(left, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-bantext.png",
             "指定した枠に用意した訳文を乗せる（OCR と自動翻訳は動かさない）",
             "元の枠", "覆って訳文を乗せた見本")
    left.delete()
img.delete()
print("GPM-TEST-OK")
