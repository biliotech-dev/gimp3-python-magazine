# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-57 素材の大きさと透明の目安を一覧にする）。外部検索・透かし AI 判定はしない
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

from gpm_core import assetcheck as M
PROC = "plug-in-gpm-assetcheck"
src, dst = fresh_dirs("assetcheck")
assets = src / "assets"
assets.mkdir(exist_ok=True)
W, H = 90, 60
data_a = blit(solid(W, H, (235, 240, 246)), W, H, 16, 12, 58, 36, (50, 120, 180))
data_b = blit(solid(W, H, (235, 240, 246), a=255), W, H, 20, 14, 50, 32, (210, 90, 60), a=128)
img_a, layer_a = make_img(W, H, data_a, "素材A")
img_b, layer_b = make_img(W, H, data_b, "素材B")
gimp_io.export_image(img_a, assets / "photo_ok.png", "png")
gimp_io.export_image(img_b, assets / "overlay_item.png", "png")
img_b.delete()
before = layer_hash(layer_a)

print("0回目：環境設定と素材フォルダの用意")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：ファイル名に ok があるだけで安全な素材だと決めつける見本")
trust = M.naive_trust_filename("photo_ok.png")
print(f"    ファイル名判定：{trust}")
check(trust, "失敗の見本では寸法も半透明も見ずに名前だけで安全と決めつけた")

print("失敗 2：外部の逆画像検索や透かし判定 API を使おうとした")
try:
    M.refuse_reverse_search()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("逆画像検索や透かし判定 API" in msg, "逆画像検索や透かし判定 API は使わないと断った")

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
st, n, lines = run(img_a, [layer_a], search_folder=assets, min_edge=400, mode="preview", output_folder=dst)
show(lines)
check(st == OK and n == 0 and list(dst.iterdir()) == [] and "2 件" in "".join(lines),
      "見るだけでは何も書かず、件数と透かし判定しない注意だけを出した")

print("2回目：一覧の CSV を書き出す")
st, n, lines = run(img_a, [layer_a], search_folder=assets, min_edge=400, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
csv_p = dst / "assetcheck.csv"
txt = csv_p.read_text(encoding="utf-8-sig") if csv_p.is_file() else ""
print(f"    表：{txt.splitlines()[1] if len(txt.splitlines()) > 1 else ''}")
check(st == OK and n == 1 and csv_p.is_file() and "小さい(400px未満)" in txt and "半透明画素あり" in txt,
      "解像度と半透明の目安を載せた一覧 CSV を書いた")

print("3回目：もう一度書き出す（上書きしない）")
st, n, lines = run(img_a, [layer_a], search_folder=assets, min_edge=400, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "assetcheck (2).csv").is_file() and layer_hash(layer_a) == before,
      "重複時は (2) を付け、元のファイルも画素も変えていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img_a, [layer_a], min_edge=400, mode="preview", output_folder=dst)
print(f"    調べるフォルダ未選択： {lines[0]}")
res.append(st != OK)
empty_dir = src / "empty"
empty_dir.mkdir(exist_ok=True)
st, n, lines = run(img_a, [layer_a], search_folder=empty_dir, min_edge=400, mode="preview", output_folder=dst)
print(f"    PNG がないフォルダ： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_assets"
if not link_dir.exists():
    link_dir.symlink_to(assets)
st, n, lines = run(img_a, [layer_a], search_folder=link_dir, min_edge=400, mode="preview", output_folder=dst)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer_a) == before,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    right, _ = make_img(W, H, solid(W, H, (247, 244, 239)), "一覧")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for idx, line in enumerate(("photo_ok: 90x60", "overlay: 半透明あり", "assetcheck.csv")):
        tl = Gimp.TextLayer.new(right, line, font, 8.0, Gimp.Unit.pixel())
        right.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(3, 10 + idx * 16)
    save_two(img_a, right, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-assetcheck.png",
             "素材の大きさと透明の目安を一覧にする（外部検索・透かし AI 判定はしない）",
             "調べた素材の例", "目安の一覧 CSV（断定なし）")
    right.delete()
img_a.delete()
print("GPM-TEST-OK")
