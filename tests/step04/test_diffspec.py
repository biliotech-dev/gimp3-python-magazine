# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-58 2 枚のレイヤーの画素差とテストメモを作る）。別の GIMP は起動しない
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

from gpm_core import diffspec as M
PROC = "plug-in-gpm-diffspec"
src, dst = fresh_dirs("diffspec")
W, H = 90, 60
base_px = blit(solid(W, H, (236, 240, 244)), W, H, 16, 14, 58, 32, (60, 115, 175))
cand_px = blit(base_px, W, H, 36, 20, 20, 18, (220, 150, 40))
img, base_layer = make_img(W, H, base_px, "基準レイヤー")
cand_layer = Gimp.Layer.new(img, "比較レイヤー", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(cand_layer, None, 0)
buf = cand_layer.get_buffer()
buf.set(Gegl.Rectangle.new(0, 0, W, H), "R'G'B'A u8", cand_px)
buf.flush()
cand_layer.update(0, 0, W, H)
before_base = layer_hash(base_layer)
before_cand = layer_hash(cand_layer)

print("0回目：環境設定と、上下に重ねた 2 枚のレイヤー")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：画素差が出ていても確かめずに合格と言い切る見本")
ign = M.naive_ignore_diff(360)
print(f"    見落とし：{ign}")
check("無視" in ign, "失敗の見本では画素差を無視して合格と言っていた")

print("失敗 2：プラグインの中から別の GIMP バッチテストを起動しようとした")
try:
    M.refuse_recursive_gimp()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("別の GIMP バッチテストは起動しません" in msg, "プラグインから別の GIMP は起動しないと断った")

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
st, n, lines = run(img, [cand_layer], test_label="sample", tolerance=2, mode="preview")
show(lines)
check(st == OK and n == 0 and len(img.get_layers()) == 2 and "差 360 / 5400" in "".join(lines),
      "見るだけではレイヤーを増やさず、差の画素数と注意だけを出した")

print("2回目：差分レイヤーを置く")
st, n, lines = run(img, [cand_layer], test_label="sample", tolerance=2, mode="apply")
show(lines)
layers = img.get_layers()
check(st == OK and len(layers) == 3 and layers[0].get_name() == "差分（見本）"
      and layer_hash(base_layer) == before_base and layer_hash(cand_layer) == before_cand,
      "差分レイヤーだけを上に置き、元の 2 枚は変えていない")

print("3回目：差分 PNG とテストメモを書く")
st, n, lines = run(img, [cand_layer], test_label="sample", tolerance=2, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
plan_p = dst / "diffspec-plan.txt"
e = load(dst / "diffspec.png")
meta = gimp_io.metadata_summary(e)
e.delete()
check(st == OK and n == 2 and (dst / "diffspec.png").is_file() and plan_p.is_file()
      and "run_batch_test.py" in plan_p.read_text(encoding="utf-8")
      and not (meta["gps"] or meta["camera"] or meta["datetime"]),
      "メタデータなしの差分 PNG とテストメモを書いた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [cand_layer], test_label="sample", tolerance=2, mode="write")
print(f"    保存先を選んでいない： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [base_layer], test_label="sample", tolerance=2, mode="preview")
print(f"    下の相手レイヤーがない： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_diff"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [cand_layer], test_label="sample", tolerance=2, mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing
      and layer_hash(base_layer) == before_base and layer_hash(cand_layer) == before_cand,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    cand_only, _ = make_img(W, H, cand_px, "比較元")
    diff_only, _ = make_img(W, H, solid(W, H, (240, 240, 240)), "差分")
    _, diff_px = M.compare_rgba(base_px, cand_px, W, H, tol=2)
    diff_only.get_layers()[0].get_buffer().set(Gegl.Rectangle.new(0, 0, W, H), "R'G'B'A u8", diff_px)
    diff_only.get_layers()[0].get_buffer().flush()
    diff_only.get_layers()[0].update(0, 0, W, H)
    save_two(cand_only, diff_only, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-diffspec.png",
             "2 枚のレイヤーの画素差とテストメモを作る（別の GIMP は起動しない）",
             "比較するレイヤー", "差が出た場所（赤）")
    cand_only.delete()
    diff_only.delete()
img.delete()
print("GPM-TEST-OK")
