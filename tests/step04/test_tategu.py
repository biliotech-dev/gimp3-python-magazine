# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-41 縦書きの文字を並べる）。AI のモデルは使わない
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
from gpm_core import tategu as M
PROC = "plug-in-gpm-tategu"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("tategu")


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





W, H = 160, 160
img, bg = make_img(W, H, solid(W, H, (250, 248, 242)), "紙")
before = layer_hash(bg)

print("0回目：環境設定と、縦書きの紙の見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：角括弧も句読点も区別せず、同じ位置に積んだ")
naive = M.naive_flat("第1回、", 80, 12, 20)
print(f"    左位置の集合：{sorted({c.x for c in naive})}")
check(len({c.x for c in naive}) == 1, "失敗の見本では、句読点も右上に寄らず同じ左位置になっている")

print("失敗 2：縦中横を自動で出そうとした")
try:
    M.refuse_auto_tcy()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動では出しません" in msg, "縦中横は自動では出さないと断った")

print("失敗 3：閉じ括弧が抜けている")
try:
    M.tokenize("第[12回")
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("`" in msg or "ありません" in msg, "閉じ括弧抜けを断った")

print("1回目：見るだけ")
st, n, lines = run(img, [bg], text="第[12]回、縦。", font_size=20, start_x=80, start_y=12, mode="preview")
show(lines)
check(st == OK and n == 0 and layer_hash(bg) == before and len(img.get_layers()) == 1
      and "縦中横 1" in "".join(lines),
      "見るだけでは、画素もレイヤーも変えず、目安だけを出した")

print("2回目：新しいレイヤーに並べる")
st, n, lines = run(img, [bg], text="第[12]回、縦。", font_size=20, start_x=80, start_y=12, mode="apply")
show(lines)
grp = next(L for L in img.get_layers() if L.get_name() == "縦書き（見本）")
children = list(grp.get_children())
tcy = next(c for c in children if c.get_text() == "12")
punct = next(c for c in children if c.get_text() == "、")
first = next(c for c in children if c.get_text() == "第")
print(f"    並べたレイヤー数：{len(children)}")
print(f"    句読点の左位置：{punct.get_offsets()[1]}（基準 {first.get_offsets()[1]}）")
check(st == OK and layer_hash(bg) == before and len(children) == 6
      and punct.get_offsets()[1] > first.get_offsets()[1] and tcy.get_text() == "12",
      "縦書きと縦中横のテキストレイヤーを並べ、元の紙は変わっていない")

print("3回目：書き出す")
st, n, lines = run(img, [bg], text="第[12]回、縦。", font_size=20, start_x=80, start_y=12, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "tategu.png").is_file()
      and (dst / "tategu.png").read_bytes().startswith(b"\x89PNG") and layer_hash(bg) == before,
      "PNG を書き、元の画素は変わっていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [bg], text="第[12]回、縦。", font_size=20, start_x=80, start_y=12, mode="write")
print(f"    保存先を選ばずに書き出す： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [bg], text="", font_size=20, start_x=80, start_y=12, mode="preview")
print(f"    文字が空： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [bg], text="第[123]回", font_size=20, start_x=80, start_y=12, mode="preview")
print(f"    3 文字の縦中横： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(bg) == before,
      "3 つとも断り、何も書き出さず、画素も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    left, _ = make_img(W, H, solid(W, H, (250, 248, 242)), "左")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for idx, ch in enumerate("第12回、縦。"):
        tl = Gimp.TextLayer.new(left, ch, font, 20.0, Gimp.Unit.pixel())
        left.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(80, 12 + idx * 23)
    save_two(left, img, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-tategu.png",
             "縦書きの文字の並びを整える（縦中横は自動では出さない）",
             "そのまま並べた例", "整えた見本（[12]・句読点）")
    left.delete()
img.delete()
print("GPM-TEST-OK")
