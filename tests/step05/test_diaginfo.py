# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-8 サポート用の診断メモを作る）。秘密や個人の情報は書かない。自動で送らない
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
from gpm_core import diaginfo as M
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


PROC = "plug-in-gpm-diaginfo"
src, dst = fresh_dirs("diaginfo")
plug = src / "sample-plug"
(plug / "gpm_core").mkdir(parents=True, exist_ok=True)
(plug / "sample-plug.py").write_text("print('sample')\n", encoding="utf-8")
(plug / "gpm_core" / "x.py").write_text("y = 1\n", encoding="utf-8")
link_plug = src / "link-plug"
(link_plug).mkdir(exist_ok=True)
(link_plug / "a.py").write_text("print(1)\n", encoding="utf-8")
if not (link_plug / "b.py").exists():
    (link_plug / "b.py").symlink_to(link_plug / "a.py")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と見本のプラグインのフォルダ")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：環境変数を全部そのまま書き出す見本")
demo_env = {"LANG": "ja_JP.UTF-8", "GPM_DEMO_API_TOKEN": "sk-demo-0000", "PATH": "/usr/bin"}
dumped = M.naive_dump_env(demo_env)
print(f"    書き出した行 {len(dumped)} 件のうち、秘密らしい名前 {M.count_secret_like(dumped)} 件")
check(M.count_secret_like(dumped) == 1, "失敗見本はトークンの行まで書き出していた")

print("失敗 2：診断メモをサポートの窓口へ自動で送ろうとした")
try:
    M.refuse_auto_send()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動で送ることはしません" in msg, "自動では送らないと断った")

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
st, n, lines = run(img, [layer], plugin_folder=plug, mode="preview")
show(lines)
check(st == OK and n == 0 and "診断メモ：sample-plug（ファイル 1 件" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは、件数だけを示した")

print("2回目：診断メモを書く")
st, n, lines = run(img, [layer], plugin_folder=plug, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
rep_txt = (dst / "diag-report.txt").read_text(encoding="utf-8")
home = str(Path.home())
path_val = os.environ.get("PATH", "/usr/bin")
check(st == OK and n == 1 and "GIMP: 3.2.8" in rep_txt and "sample-plug.py" in rep_txt and "gpm_core" in rep_txt
      and path_val not in rep_txt and (home == "/" or home not in rep_txt) and "ほかの環境変数" in rep_txt,
      "GIMP の版と SHA256 を書き、PATH の中身とホームの場所は書かなかった")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], plugin_folder=plug, mode="write", output_folder=dst)
check(st2 == OK and n2 == 1 and (dst / "diag-report (2).txt").exists(), "既存のメモを上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], plugin_folder=link_plug, mode="preview")
print(f"    リンクが入ったフォルダ： {lines[0]}")
res.append(st != OK)
empty = src / "empty-plug"
empty.mkdir(exist_ok=True)
st, n, lines = run(img, [layer], plugin_folder=empty, mode="preview")
print(f"    空のフォルダ： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], plugin_folder=plug, mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-diaginfo.png",
        "サポート用の診断メモを作る（秘密や個人の情報は書かない）",
        "決めた項目だけを集める",
        ['GIMP・Python・OS の版', '環境変数は 5 つの名前だけ', 'ホームは ~ に置きかえ', 'ファイルの SHA256'],
        "読んでから自分で渡す",
        ['diag-report.txt', 'トークンや PATH は書かない', 'コンピューター名も書かない', '自動では送らない'],
    )
img.delete()
print("GPM-TEST-OK")
