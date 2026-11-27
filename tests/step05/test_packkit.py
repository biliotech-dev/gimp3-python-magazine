# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-1 素材パックを安全にまとめて配布する見本）。価格や販売は扱わない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import packkit as M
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


def save_diagram(path, title, left_cap, left_lines, right_cap, right_lines):
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    probe = Gimp.Image.new(2000, 80, Gimp.ImageBaseType.RGB)
    pt = Gimp.TextLayer.new(probe, title, font, 22.0, Gimp.Unit.pixel())
    probe.insert_layer(pt, None, 0)
    title_w = pt.get_width()
    probe.delete()
    pw, ph = 300, 170
    out_w = max(pw * 2 + 80, title_w + 80)
    out_h = ph + 140
    out = Gimp.Image.new(out_w, out_h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, out_w, out_h, "#F7F4EF")
    t = Gimp.TextLayer.new(out, title, font, 22.0, Gimp.Unit.pixel())
    out.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#222222"))
    t.set_offsets(20, 16)
    for idx, (x, bg, bd, cap, ls) in enumerate([
        (20, "#EAF2FA", "#3B78B8", left_cap, left_lines),
        (40 + pw, "#EEF6EC", "#2E7D32", right_cap, right_lines),
    ]):
        gimp_io.add_rect_layer(out, None, f"box{idx}", x, 74, pw, ph, bd)
        gimp_io.add_rect_layer(out, None, f"in{idx}", x + 3, 77, pw - 6, ph - 6, bg)
        for li, text_line in enumerate(ls):
            tl = Gimp.TextLayer.new(out, text_line, font, 14.0, Gimp.Unit.pixel())
            out.insert_layer(tl, None, 0)
            tl.set_color(Gegl.Color.new("#1F2933"))
            tl.set_offsets(x + 14, 92 + li * 28)
        cl = Gimp.TextLayer.new(out, cap, font, 16.0, Gimp.Unit.pixel())
        out.insert_layer(cl, None, 0)
        cl.set_color(Gegl.Color.new("#444444"))
        cl.set_offsets(x, 74 + ph + 10)
    out.flatten()
    gimp_io.export_image(out, path, "png")
    out.delete()


PROC = "plug-in-gpm-packkit"
src, dst = fresh_dirs("packkit")
(src / "brush-soft.gbr").write_bytes(b"GIMP-BRUSH-SAMPLE")
(src / "swatch.gpl").write_text("GIMP Palette\nName: Calm\n0 0 0 Black\n", encoding="utf-8")
(src / "skip_me.py").write_text("print('ignore')\n", encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と素材フォルダ")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：ZIP の項目名を検査せずそのままつなぐ見本（Zip Slip）")
bad_p = M.naive_extract_unsafe(dst, "../../evil.txt")
print(f"    素朴な結合：{bad_p}")
try:
    M.check_zip_member(dst, "../../evil.txt")
    blocked = ""
except Exception as e:
    blocked = str(e)
print(f"    {blocked}")
check("拒否" in blocked, "Zip Slip の項目名を検査で止めた")

print("失敗 2：GPL 系ライセンスの混入を断る")
try:
    M.refuse_unsafe_license("GPL-3.0", "sample-pack")
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("GPL" in msg, "GPL 系ライセンス混入を断った")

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
st, n, lines = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="CC0-1.0", author_name="biliotech", mode="preview")
show(lines)
check(st == OK and n == 0 and "2 件" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは許可拡張子 2 件だけ数え、何も書き出さない")

print("2回目：一覧と SHA256 と ZIP を作る")
st, n, lines = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="CC0-1.0", author_name="biliotech", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
members = M.inspect_zip_bytes(dst / "calm-pack.zip", dst / "check")
check(st == OK and n == 3 and (dst / "pack-manifest.csv").is_file() and (dst / "PACK-NOTICE.txt").is_file()
      and "calm-pack/brush-soft.gbr" in members and "calm-pack/skip_me.py" not in members,
      "CSV・権利メモ・Zip Slip 検査通過の ZIP を書き出し、.py は除外した")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="CC0-1.0", author_name="biliotech", mode="write", output_folder=dst)
check(st2 == OK and n2 == 3 and (dst / "calm-pack (2).zip").is_file(), "既存 ZIP を上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="CC0-1.0", author_name="biliotech", mode="write")
print(f"    保存先を選んでいない： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="GPL-3.0", author_name="biliotech", mode="preview")
print(f"    GPL を混ぜた： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], source_folder=src, pack_name="calm-pack", license_name="CC0-1.0", author_name="biliotech", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-packkit.png",
        "素材パックを安全にまとめて配布する見本（価格や販売は扱わない）",
        "素材フォルダの選別",
        ["brush-soft.gbr (OK)", "swatch.gpl (OK)", "skip_me.py (除外)", "ライセンス: CC0-1.0"],
        "配布 ZIP と権利・SHA256",
        ["calm-pack.zip (検査済み)", "pack-manifest.csv", "PACK-NOTICE.txt", "Zip Slip / GPL 混入を拒否"],
    )
img.delete()
print("GPM-TEST-OK")
