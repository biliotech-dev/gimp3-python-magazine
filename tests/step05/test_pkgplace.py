# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-3 配布先パス・権限・ハッシュの配置計画を作る）。OS の仕組みは自動で書き換えない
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
from gpm_core import pkgplace as M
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


PROC = "plug-in-gpm-pkgplace"
src, dst = fresh_dirs("pkgplace")
pdir = src / "sample-plug"
pdir.mkdir()
(pdir / "sample-plug.py").write_text("#!/usr/bin/env python3\nprint('ok')\n", encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定とプラグイン見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：Flatpak にホーム全体権限を足そうとする見本")
bad_perm = M.naive_broad_permission("linux-flatpak")
print(f"    過剰権限：{bad_perm}")
check("--filesystem=home" in bad_perm, "失敗見本は --filesystem=home を要求していた")

print("失敗 2：OS の設定フォルダへ自動で書き込もうとした")
try:
    M.refuse_system_install()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("自動コピー・権限変更は行いません" in msg, "OS の設定フォルダ自動変更を断った")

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
st, n, lines = run(img, [layer], plugin_folder=pdir, target_kind="linux-flatpak", mode="preview")
show(lines)
check(st == OK and n == 0 and "org.gimp.GIMP/config/GIMP/3.2/plug-ins" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは Flatpak 版の配置先メモだけを示した")

print("2回目：配置計画メモを書く")
st, n, lines = run(img, [layer], plugin_folder=pdir, target_kind="windows-msstore", mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
plan_txt = (dst / "install-plan.txt").read_text(encoding="utf-8")
check(st == OK and n == 1 and "SHA256:" in plan_txt and "sample-plug.py" in plan_txt and "GIMP\\3.2\\plug-ins" in plan_txt,
      "配置先・最小権限方針・SHA256 をメモへ書き出した")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], plugin_folder=pdir, target_kind="macos", mode="write", output_folder=dst)
check(st2 == OK and n2 == 1 and (dst / "install-plan (2).txt").is_file(), "既存計画メモを上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], plugin_folder=pdir, target_kind="linux-flatpak", mode="write")
print(f"    保存先を選んでいない： {lines[0]}")
res.append(st != OK)
bad_dir = src / "empty_plug"
bad_dir.mkdir()
st, n, lines = run(img, [layer], plugin_folder=bad_dir, target_kind="linux-flatpak", mode="preview")
print(f"    空のフォルダ： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], plugin_folder=pdir, target_kind="linux-flatpak", mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-pkgplace.png",
        "配布先パス・権限・ハッシュの配置計画を作る（OS の仕組みは自動で書き換えない）",
        "3つのOSと導入形態",
        ["Linux (標準 / Flatpak / Snap)", "Windows (標準 / MS Store)", "macOS (公式 .dmg)", "ホーム全体権限は足さない"],
        "配置計画と SHA256",
        ["install-plan.txt", "配置先の目安（要実機確認）", "SHA256 控え付き", "自動上書き・自動導入なし"],
    )
img.delete()
print("GPM-TEST-OK")
