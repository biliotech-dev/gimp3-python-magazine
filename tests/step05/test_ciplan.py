# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ5-4 3 つの OS 向け確認設定と SHA 固定を点検する）。GitHub 送信・push はしない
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
from gpm_core import ciplan as M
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


PROC = "plug-in-gpm-ciplan"
src, dst = fresh_dirs("ciplan")
sha40 = "3d3c42e5aac5ba805825da76410c181273ba90b1"
good_yml = src / "ci.yml"
good_yml.write_text(
    f"permissions:\n  contents: read\nenv:\n  PYTHONUTF8: '1'\nmatrix:\n  os: [ubuntu-latest, windows-latest, macos-latest]\nsteps:\n  - uses: actions/checkout@{sha40}\n",
    encoding="utf-8",
)
bad_tag_yml = src / "bad_tag.yml"
bad_tag_yml.write_text("permissions:\n  contents: read\nsteps:\n  - uses: actions/checkout@v4\n", encoding="utf-8")
bad_perm_yml = src / "bad_perm.yml"
bad_perm_yml.write_text(f"permissions:\n  contents: write\nsteps:\n  - uses: actions/checkout@{sha40}\n", encoding="utf-8")

img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
layer = Gimp.Layer.new(img, "地", 64, 64, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
img.insert_layer(layer, None, 0)

print("0回目：環境設定と YAML 見本")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：@v4 のような変わるタグのままで固定しない見本")
bad_u = M.naive_unpinned_uses("actions/checkout@v4")
print(f"    タグ指定：{bad_u}")
check("@v4" in bad_u, "失敗見本は @v4 のタグ指定にしていた")

print("失敗 2：git push や遠隔 CI を起動しようとした")
try:
    M.refuse_remote_ci()
    msg = ""
except Exception as e:
    msg = str(e)
print(f"    {msg}")
check("遠隔実行は行いません" in msg, "プラグインから遠隔 CI 起動はしないと断った")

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
st, n, lines = run(img, [layer], workflow_file=good_yml, mode="preview")
show(lines)
check(st == OK and n == 0 and "SHA固定 1 件" in "".join(lines) and list(dst.iterdir()) == [],
      "見るだけでは SHA 固定件数と OS 3 種を表示した")

print("2回目：点検メモを書く")
st, n, lines = run(img, [layer], workflow_file=good_yml, mode="write", output_folder=dst)
show([l for l in lines if l.startswith("→")])
rep_txt = (dst / "ci-check-report.txt").read_text(encoding="utf-8")
check(st == OK and n == 1 and "最小権限 (contents: read): はい" in rep_txt,
      "SHA 固定・3 OS・最小権限の点検メモを書き出した")

print("3回目：上書きしない")
st2, n2, _ = run(img, [layer], workflow_file=good_yml, mode="write", output_folder=dst)
check(st2 == OK and n2 == 1 and (dst / "ci-check-report (2).txt").is_file(), "既存メモを上書きせず (2) を付けた")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
st, n, lines = run(img, [layer], workflow_file=bad_tag_yml, mode="preview")
print(f"    @v4 タグ指定： {lines[0]}")
res.append(st != OK)
st, n, lines = run(img, [layer], workflow_file=bad_perm_yml, mode="preview")
print(f"    contents: write： {lines[0]}")
res.append(st != OK)
link_dir = src / "link_out"
if not link_dir.exists():
    link_dir.symlink_to(dst)
st, n, lines = run(img, [layer], workflow_file=good_yml, mode="write", output_folder=link_dir)
print(f"    リンクのフォルダ： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing,
      "3 つとも断り、何も書き出していない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save_diagram(
        Path(os.environ["GPM_SAVE_IMAGES"]) / "step05-ciplan.png",
        "3 つの OS 向け確認設定と SHA 固定を点検する（外部送信・push はしない）",
        "YAML の安全点検",
        ["actions/checkout@40桁SHA", "@v4 タグ指定は拒否", "permissions: contents: read", "ubuntu / windows / macos"],
        "手元の点検メモ",
        ["ci-check-report.txt", "SHA固定 1 件 / OS 3 種", "PYTHONUTF8: '1' を確認", "git push / API 実行なし"],
    )
img.delete()
print("GPM-TEST-OK")
