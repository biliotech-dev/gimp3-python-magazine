# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-9 拡張機能パッケージ（.gex）の下書きを作る）。GIMP へ自動では入れない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import gexpack as M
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


from gpm_core import packkit
import zipfile
PROC = "plug-in-gpm-gexpack"
src, dst = fresh_dirs("gexpack")
plug = src / "sample-plug"
(plug / "gpm_core" / "__pycache__").mkdir(parents=True, exist_ok=True)
(plug / "sample-plug.py").write_text("#!/usr/bin/env python3\nprint('sample')\n", encoding="utf-8")
(plug / "gpm_core" / "x.py").write_text("y = 1\n", encoding="utf-8")
(plug / "gpm_core" / "__pycache__" / "x.cpython-313.pyc").write_bytes(b"\0")
bad_plug = src / "bad-plug"
bad_plug.mkdir(exist_ok=True)
(bad_plug / "bad-plug.py").write_text("print(1)\n", encoding="utf-8")
(bad_plug / "setup.sh").write_text("echo\n", encoding="utf-8")
FIELDS_OK = dict(ext_id="org.example.sample-plug", ext_name="見本 <プラグイン>", summary="GPM の見本",
                 version="1.0.0", license="MIT")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と見本のプラグインのフォルダ")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：名前をそのまま XML に差しこむ見本")
naive = M.naive_metainfo("org.example.sample-plug", "</name><custom>勝手な値</custom><name>")
print(f"    {naive}")
check("<custom>勝手な値</custom>" in naive, "失敗見本は名前から別の項目を足されていた")

print("失敗 2：GIMP の拡張機能のフォルダへ自動で入れようとした")
try:
    M.refuse_auto_install()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動でコピーしたり" in msg, "自動では入れないと断った")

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
st, n, lines = run(img, [layer], plugin_folder=plug, mode="preview", **FIELDS_OK)
show(lines)
check(st == OK and n == 0 and "外したキャッシュ 1 件" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは、中身の件数と入口だけを示した")

print("2回目：.gex と控えを書く")
st, n, lines = run(img, [layer], plugin_folder=plug, mode="write", output_folder=dst, **FIELDS_OK)
show([l for l in lines if l.startswith("→")])
gex = dst / "org.example.sample-plug-1.0.0.gex"
names = packkit.inspect_zip_bytes(gex, src / "probe")
with zipfile.ZipFile(gex) as zf:
    meta = zf.read("org.example.sample-plug/org.example.sample-plug.metainfo.xml").decode("utf-8")
    mode = zf.getinfo("org.example.sample-plug/sample-plug.py").external_attr >> 16
sums = (dst / "org.example.sample-plug-1.0.0.gex.sha256.txt").read_text(encoding="utf-8")
print(f"    中のファイル：{len(names)} 件")
for nm in names:
    print("      " + nm)
check(st == OK and n == 2 and "見本 &lt;プラグイン&gt;" in meta and ">sample-plug.py</value>" in meta
      and not any("__pycache__" in x for x in names) and (mode & 0o777) == 0o755
      and hashlib.sha256(gex.read_bytes()).hexdigest() in sums,
      ".gex と SHA256 の控えを書き出した（キャッシュは外し、名前は escape した）")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], plugin_folder=plug, mode="write", output_folder=dst, **FIELDS_OK)
check(st2 == OK and n2 == 2 and (dst / "org.example.sample-plug-1.0.0 (2).gex").exists(), "既存の .gex を上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], plugin_folder=plug, mode="preview", **{**FIELDS_OK, "ext_id": "Sample Plug"})
print(f"    ID の形が違う： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], plugin_folder=bad_plug, mode="preview", **{**FIELDS_OK, "ext_id": "org.example.bad-plug"})
print(f"    .sh が入ったフォルダ： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], plugin_folder=plug, mode="write", output_folder=link_dir, **FIELDS_OK)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-gexpack.png",
        "拡張機能パッケージ（.gex）の下書きを作る（自動では入れない）",
        "フォルダを点検してまとめる",
        ['ID/ID.metainfo.xml', '名前は escape してから入れる', '__pycache__ は外す', '.sh や .exe は断る'],
        ".gex と控えを書く",
        ['org.example.sample-plug-1.0.0.gex', '本体だけ実行の許可 755', 'SHA256 の控え', '入れるのは人が確かめてから'],
    )
img.delete()
print("GPM-TEST-OK")
