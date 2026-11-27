# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-50 選んだ同期用フォルダへ上書きせず書き出す）。クラウド API は使わない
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
from gpm_core import syncbox as M
PROC = "plug-in-gpm-syncbox"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("syncbox")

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

W, H = 90, 60
data = blit(solid(W, H, (235, 240, 245)), W, H, 18, 12, 54, 36, (40, 120, 190))
img, layer = make_img(W, H, data, "共有見本")
before = layer_hash(layer)

print("0回目：環境設定と、書き出す見本の絵")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：既存のファイルがあっても同じ名前で上書きしようとした")
ow = M.naive_overwrite_name(dst, "share_draft.png")
print(f"    上書き先：{ow.name}")
check(ow.name == "share_draft.png", "失敗の見本では、重複を確かめず同じ名前を返した")

print("失敗 2：クラウド API と自動共有にしようとした")
try:
    M.refuse_cloud_api()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("クラウド各社の API 呼び出し" in msg, "クラウド API は使わないと断った")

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
st, n, lines = run(img, [layer], file_stem="share_draft", mode="preview", output_folder=dst)
show(lines)
check(st == OK and n == 0 and list(dst.iterdir()) == [] and "share_draft.png" in "".join(lines),
      "見るだけでは、何も書かず、予定ファイル名と共有の注意を出した")

print("2回目：書き出して一覧を残す")
st, n, lines = run(img, [layer], file_stem="share_draft", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
csv_p = dst / "syncbox-manifest.csv"
txt = csv_p.read_text(encoding="utf-8-sig") if csv_p.is_file() else ""
print(f"    表：{txt.splitlines()[1] if len(txt.splitlines()) > 1 else ''}")
e = load(dst / "share_draft.png")
meta = gimp_io.metadata_summary(e)
e.delete()
check(st == OK and n == 2 and (dst / "share_draft.png").is_file() and csv_p.is_file()
      and not (meta["gps"] or meta["camera"] or meta["datetime"]),
      "メタデータなしの PNG と一覧 CSV を書いた")

print("3回目：もう一度書き出す（上書きしない）")
st, n, lines = run(img, [layer], file_stem="share_draft", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 2 and (dst / "share_draft (2).png").is_file()
      and (dst / "syncbox-manifest (2).csv").is_file() and layer_hash(layer) == before,
      "重複時は (2) を付け、元のファイルも画素も変えていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], file_stem="share_draft", mode="write")
print(f"    フォルダを選んでいない： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_sync"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], file_stem="share_draft", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], file_stem="share_draft", mode="preview", output_folder=dst)
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    right, _ = make_img(W, H, solid(W, H, (247, 244, 239)), "一覧")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for idx, line in enumerate(("share_draft.png", "share_draft (2).png")):
        tl = Gimp.TextLayer.new(right, line, font, 9.0, Gimp.Unit.pixel())
        right.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(4, 12 + idx * 18)
    save_two(img, right, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-syncbox.png",
             "同期用フォルダへ上書きせず書き出す（クラウド API は使わない）",
             "書き出す見本", "上書きなしの控え一覧")
    right.delete()
img.delete()
print("GPM-TEST-OK")
