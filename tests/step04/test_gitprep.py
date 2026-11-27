# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-51 Git 用の控え PNG と LFS 設定例を出す）。git コマンドは呼ばない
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

from gpm_core import gitprep as M
PROC = "plug-in-gpm-gitprep"
src, dst = fresh_dirs("gitprep")
W, H = 90, 60
data = blit(solid(W, H, (238, 242, 246)), W, H, 16, 12, 58, 36, (45, 110, 175))
img, layer = make_img(W, H, data, "Git用見本")
before = layer_hash(layer)

print("0回目：環境設定と、控え PNG を作る絵")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：既存の .gitattributes をそのまま上書きする見本")
ow = M.naive_overwrite_gitattr(dst)
print(f"    上書き先：{ow.name}")
check(ow.name == ".gitattributes", "失敗の見本では既存の .gitattributes をそのまま上書きしようとした")

print("失敗 2：プラグインから git コマンドを自動実行しようとした")
try:
    M.refuse_git_exec()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動では実行しません" in msg, "git コマンドの自動実行はしないと断った")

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
st, n, lines = run(img, [layer], file_stem="hero_v1", mode="preview", output_folder=dst)
show(lines)
check(st == OK and n == 0 and list(dst.iterdir()) == [] and "hero_v1_preview.png" in "".join(lines),
      "見るだけでは何も書かず、予定ファイル名と git を呼ばない注意を出した")

print("2回目：控え PNG・gitattributes.sample・CSV を書き出す")
st, n, lines = run(img, [layer], file_stem="hero_v1", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
csv_p = dst / "gitprep.csv"
txt = csv_p.read_text(encoding="utf-8-sig") if csv_p.is_file() else ""
print(f"    表：{txt.splitlines()[1] if len(txt.splitlines()) > 1 else ''}")
e = load(dst / "hero_v1_preview.png")
meta = gimp_io.metadata_summary(e)
e.delete()
check(st == OK and n == 3 and (dst / "hero_v1_preview.png").is_file() and (dst / "gitattributes.sample").is_file()
      and csv_p.is_file() and not (meta["gps"] or meta["camera"] or meta["datetime"]),
      "メタデータなしの控え PNG と設定例・CSV を書いた")

print("3回目：もう一度書き出す（既存 .gitattributes も前のも上書きしない）")
(dst / ".gitattributes").write_text("# user original\n", encoding="utf-8")
st, n, lines = run(img, [layer], file_stem="hero_v1", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 3 and (dst / "hero_v1_preview (2).png").is_file()
      and (dst / "gitattributes (2).sample").is_file()
      and (dst / ".gitattributes").read_text(encoding="utf-8") == "# user original\n"
      and layer_hash(layer) == before,
      "重複時は (2) を付け、既存の .gitattributes も元の画素も変えていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], file_stem="hero_v1", mode="write")
print(f"    フォルダを選んでいない： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_git"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], file_stem="hero_v1", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
group = Gimp.GroupLayer.new(img, "グループ")
img.insert_layer(group, None, 0)
st, n, lines = run(img, [group], file_stem="hero_v1", mode="preview", output_folder=dst)
print(f"    グループのレイヤー： {lines[0]}")
res.append(st != OK)
img.remove_layer(group)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    right, _ = make_img(W, H, solid(W, H, (247, 244, 239)), "控え")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for idx, line in enumerate(("hero_v1_preview.png", "gitattributes.sample", "gitprep.csv")):
        tl = Gimp.TextLayer.new(right, line, font, 8.0, Gimp.Unit.pixel())
        right.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(3, 10 + idx * 16)
    save_two(img, right, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-gitprep.png",
             "Git 用の控え PNG と LFS 設定例を出す（git コマンドは呼ばない）",
             "元の見本", "上書きなしの控えファイル")
    right.delete()
img.delete()
print("GPM-TEST-OK")
