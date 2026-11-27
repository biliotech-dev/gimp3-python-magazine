# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-56 指定した枠を黒く塗りつぶして隠す）。OCR・自動検出は使わない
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
OK = Gimp.PDBStatusType.SUCCESS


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


def layer_hash(layer):
    w, h = layer.get_width(), layer.get_height()
    return hashlib.sha256(bytes(layer.get_buffer().get(
        Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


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

from gpm_core import redactbox as M
PROC = "plug-in-gpm-redactbox"
src, dst = fresh_dirs("redactbox")
W, H = 90, 60
base = solid(W, H, (242, 240, 236))
base = blit(base, W, H, 16, 18, 56, 22, (65, 115, 185))
img, layer = make_img(W, H, base, "書類見本")
before = layer_hash(layer)

print("0回目：環境設定と、黒塗りで隠す見本の絵")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：ぼかしだけで確実に隠れたと言い切る見本")
blur_msg = M.naive_blur_instead(56, 22)
print(f"    曖昧な隠し方：{blur_msg}")
check("ぼかしをかけました" in blur_msg, "失敗の見本では単色塗りつぶしでなくぼかしだけで済ませていた")

print("失敗 2：OCR や個人情報の自動検出モデルを動かそうとした")
try:
    M.refuse_ocr()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("OCR や個人情報の自動検出モデル" in msg, "OCR や自動検出モデルは使わないと断った")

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
st, n, lines = run(img, [layer], box_x=16, box_y=18, box_w=56, box_h=22, mode="preview")
show(lines)
check(st == OK and n == 0 and len(img.get_layers()) == 1 and "OCR・自動検出は使わない" in "".join(lines),
      "見るだけではレイヤーを増やさず、指定枠と確認の注意を出した")

print("2回目：新しいレイヤーに黒塗りを置く")
st, n, lines = run(img, [layer], box_x=16, box_y=18, box_w=56, box_h=22, mode="apply")
show(lines)
layers = img.get_layers()
check(st == OK and len(layers) == 2 and layers[0].get_name() == "黒塗り（見本）" and layer_hash(layer) == before,
      "新しいレイヤーにだけ黒塗りを置き、元の画素は変えていない")

print("3回目：メタデータなしで書き出す")
st, n, lines = run(img, [layer], box_x=16, box_y=18, box_w=56, box_h=22, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
e = load(dst / "redactbox.png")
meta = gimp_io.metadata_summary(e)
e.delete()
check(st == OK and n == 1 and (dst / "redactbox.png").is_file()
      and not (meta["gps"] or meta["camera"] or meta["datetime"]),
      "メタデータなしの PNG に書き出した")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], box_x=16, box_y=18, box_w=56, box_h=22, mode="write")
print(f"    保存先を選んでいない： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], box_x=70, box_y=18, box_w=40, box_h=22, mode="preview")
print(f"    枠が画像の外： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], box_x=16, box_y=18, box_w=56, box_h=22, mode="preview")
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    orig_img, _ = make_img(W, H, base, "元")
    save_two(orig_img, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-redactbox.png",
             "指定した枠を黒く塗りつぶして隠す（OCR・自動検出は使わない）",
             "元の見本", "指定した枠を単色で黒塗り")
    orig_img.delete()
img.delete()
print("GPM-TEST-OK")
