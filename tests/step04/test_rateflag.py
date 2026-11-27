# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-23 星と色の印を付ける）。AI は使わない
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
from gpm_core import rateflag as R, gimp_io, pngio
PROC = "plug-in-gpm-rateflag"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("rateflag")


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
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


print("0回目：環境設定と、印を付ける見本のファイル名")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
(src / "a.png").write_bytes(pngio.write(2, 2, 4, [bytes((10, 10, 10, 255) * 2)] * 2))
photo = hashlib.sha256((src / "a.png").read_bytes()).hexdigest()
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：印を、画像ファイルの中へ書き込もうとした")
touched = []
R.naive_write_image(str(src / "a.png"), touched)
print(f"    書き込もうとした場所：{Path(touched[0]).name}")
check(touched[0].endswith("a.png"), "失敗の見本では、画像の場所を足した（実際には書いていない）")

print("失敗 2：フォルダの外を指す名前を書こうとした")
try:
    R.check_name("../secret.jpg")
    pref, pmsg = False, ""
except R.RateFlagError as e:
    pref, pmsg = True, str(e)
print(f"    {pmsg}")
check(pref, "フォルダの外を指す名前は断った")

print("失敗 3：写真管理ソフトにしようとした")
try:
    R.refuse_catalog()
    cref, cmsg = False, ""
except R.RateFlagError as e:
    cref, cmsg = True, str(e)
print(f"    {cmsg}")
check(cref and "写真管理" in cmsg, "写真管理ソフトにはならないと断った")

print("1回目：見るだけ")
st, n, lines = run(target_folder=src, file_name="a.png", star="3", color="赤", pick="採用")
show(lines)
check(st == OK and n == 0 and not (src / "ratings.csv").exists()
      and hashlib.sha256((src / "a.png").read_bytes()).hexdigest() == photo and R.NOTE in lines,
      "見るだけでは、表も画像も変えていない")

print("2回目：表に書く")
st, n, lines = run(target_folder=src, file_name="a.png", star="3", color="赤", pick="採用", mode="write")
show(lines)
txt = (src / "ratings.csv").read_text(encoding="utf-8-sig")
print(f"    表：{txt.splitlines()[1] if len(txt.splitlines())>1 else txt[:40]}")
check(st == OK and "a.png" in txt and "3" in txt and "赤" in txt and "採用" in txt
      and hashlib.sha256((src / "a.png").read_bytes()).hexdigest() == photo,
      "CSV に印を書き、元の画像は変えていない")

print("3回目：同じ表に、もう 1 件足す")
st, n, lines = run(target_folder=src, file_name="b.png", star="0", color="なし", pick="なし", mode="write")
txt = (src / "ratings.csv").read_text(encoding="utf-8-sig")
print(f"    行数：{len([l for l in txt.splitlines() if l])}")
check(st == OK and "a.png" in txt and "b.png" in txt
      and hashlib.sha256((src / "a.png").read_bytes()).hexdigest() == photo,
      "前の行を残して足し、元の画像は変えていない")

print("4回目：断る場面")
listing = sorted(p.name for p in src.iterdir())
res = []
st, n, lines = run(file_name="a.png", star="3", color="赤", pick="採用", mode="write")
print(f"    フォルダを選んでいない： {lines[0]}")
res.append(st != OK)
st, n, lines = run(target_folder=src, file_name="../secret.jpg", star="1", color="なし", pick="なし", mode="write")
print(f"    フォルダの外の名前： {lines[0]}")
res.append(st != OK)
st, n, lines = run(target_folder=src, file_name="", star="3", color="赤", pick="採用", mode="write")
print(f"    ファイル名が空： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in src.iterdir()) == listing
      and hashlib.sha256((src / "a.png").read_bytes()).hexdigest() == photo,
      "3 つとも断り、表も画像も変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    rows = [l.split(",") for l in txt.replace("\r\n", "\n").splitlines() if l]
    out = Gimp.Image.new(1200, 360, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 360, "#FFFFFF")
    title = Gimp.TextLayer.new(out, "星と色の印を付ける（写真管理ソフトにはならない）", font, 28.0, Gimp.Unit.pixel())
    out.insert_layer(title, None, 0)
    title.set_color(Gegl.Color.new("#222222"))
    title.set_offsets(36, 22)
    for y, r in enumerate(rows[:4]):
        top = 96 + y * 60
        if y % 2 == 0:
            gimp_io.add_rect_layer(out, None, "帯", 20, top - 10, 1160, 60, "#F2EFEA")
        for x, v in zip((36, 280, 520, 760), r[:4]):
            t = Gimp.TextLayer.new(out, v or " ", font, 22.0, Gimp.Unit.pixel())
            out.insert_layer(t, None, 0)
            t.set_color(Gegl.Color.new("#333333"))
            t.set_offsets(x, top)
    out.flatten()
    gimp_io.export_image(out, save / "step04-rateflag.png", "png")
    out.delete()
print("GPM-TEST-OK")
