# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-53 バッチ実行用の引数リストを作る）。シェル実行はしない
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

from gpm_core import clirunner as M
PROC = "plug-in-gpm-clirunner"
src, dst = fresh_dirs("clirunner")
in_dir = src / "in_imgs"
in_dir.mkdir(exist_ok=True)
recipe_p = src / "recipe.json"
recipe_p.write_text('{"steps":[{"do":"resize","long_edge":40}],"output":{"format":"png"}}', encoding="utf-8")
W, H = 90, 60
data = blit(solid(W, H, (244, 240, 234)), W, H, 14, 14, 62, 32, (165, 95, 40))
img, layer = make_img(W, H, data, "計画見本")
before = layer_hash(layer)

print("0回目：環境設定とレシピ JSON")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：シェル文字列でコマンドを組み立てて危険文字が混ざる見本")
cmd = M.naive_shell_line("in; rm -rf /")
print(f"    文字列連結：{cmd}")
check("; rm -rf /" in cmd, "失敗の見本ではシェル文字列連結に危険文字がそのまま入った")

print("失敗 2：プラグインからシェル実行や再帰起動をしようとした")
try:
    M.refuse_shell_exec()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("shell=True" in msg, "シェル実行はしないと断った")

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
st, n, lines = run(img, [layer], recipe_file=recipe_p, in_folder=in_dir, out_folder=dst, mode="preview")
show(lines)
check(st == OK and n == 0 and list(dst.iterdir()) == [] and "引数リスト" in "".join(lines),
      "見るだけでは何も書かず、見込み寸法と引数リストを出した")

print("2回目：引数メモを書き出す")
st, n, lines = run(img, [layer], recipe_file=recipe_p, in_folder=in_dir, out_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
plan_p = dst / "clirunner-plan.txt"
check(st == OK and n == 1 and plan_p.is_file() and "引数リスト" in plan_p.read_text(encoding="utf-8"),
      "引数メモを書き出した")

print("3回目：もう一度書き出す（上書きしない）")
st, n, lines = run(img, [layer], recipe_file=recipe_p, in_folder=in_dir, out_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and n == 1 and (dst / "clirunner-plan (2).txt").is_file() and layer_hash(layer) == before,
      "重複時は (2) を付け、元のファイルも画素も変えていない")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], in_folder=in_dir, out_folder=dst, mode="preview")
print(f"    JSON を選んでいない： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], recipe_file=recipe_p, in_folder=in_dir, out_folder=in_dir, mode="preview")
print(f"    入出力が同じフォルダ： {lines[0]}")
res.append(st != OK)
link_json = src / "link.json"
if not link_json.exists():
    link_json.symlink_to(recipe_p)
st, n, lines = run(img, [layer], recipe_file=link_json, in_folder=in_dir, out_folder=dst, mode="preview")
print(f"    リンクの JSON： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing and layer_hash(layer) == before,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    right, _ = make_img(W, H, solid(W, H, (247, 244, 239)), "計画")
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    for idx, line in enumerate(("shell=False", "resize:40", "clirunner-plan.txt")):
        tl = Gimp.TextLayer.new(right, line, font, 8.0, Gimp.Unit.pixel())
        right.insert_layer(tl, None, 0)
        tl.set_color(Gegl.Color.new("#222222"))
        tl.set_offsets(3, 10 + idx * 16)
    save_two(img, right, Path(os.environ["GPM_SAVE_IMAGES"]) / "step04-clirunner.png",
             "バッチ実行用の引数リストを作る（シェル実行はしない）",
             "対象画像のサイズ見本", "引数リストと計画メモ")
    right.delete()
img.delete()
print("GPM-TEST-OK")
