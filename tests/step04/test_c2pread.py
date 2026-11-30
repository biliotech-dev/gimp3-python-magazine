# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-21 出自の情報を読む）。AI は使わない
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
from gpm_core import c2pread as T, gimp_io, pngio
PROC = "plug-in-gpm-c2pread"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("c2pread")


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


print("0回目：環境設定と、テストの PNG（Python で組み立てた。署名はない）")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
(src / "見本.png").write_bytes(T.sample_bytes())
(src / "link.png").symlink_to(src / "見本.png")
(src / "plain.png").write_bytes(pngio.write(1, 1, 4, [bytes((10, 10, 10, 255))]))
print(f"    見本 { (src / '見本.png').stat().st_size } バイト")
before = hashlib.sha256((src / "見本.png").read_bytes()).hexdigest()
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：箱があるだけで『正しい』と言い切った")
print(f"    言い切り：{T.naive_trust(True)}")
check(T.naive_trust(True) == "正しい出自です", "失敗の見本では、箱があるだけで正しいと言い切った")

print("失敗 2：出自の情報を書き込もうとした")
try:
    T.refuse_sign()
    sref, smsg = False, ""
except T.C2pError as e:
    sref, smsg = True, str(e)
print(f"    {smsg}")
check(sref and "証明しません" in smsg, "書き込みと署名は断った")

print("失敗 3：外の C2PA のツールを使おうとした")
try:
    T.refuse_lib()
    lref, lmsg = False, ""
except T.C2pError as e:
    lref, lmsg = True, str(e)
print(f"    {lmsg}")
check(lref and "c2pa-python" in lmsg, "外のツールは使わずに断った")

print("1回目：見るだけ")
st, n, lines = run(c2pa_file=src / "見本.png", output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()) and "証明しません" in lines[0] and T.NOTE in lines,
      "見るだけでは、何も書き出さず、真正性は証明しないと出した")

print("2回目：報告を書き出す")
st, n, lines = run(c2pa_file=src / "見本.png", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
txt = (dst / "c2pa-read.csv").read_text(encoding="utf-8-sig")
print(f"    報告に caBX がある：{'caBX' in txt}")
check(st == OK and n == 1 and "caBX" in txt
      and hashlib.sha256((src / "見本.png").read_bytes()).hexdigest() == before,
      "CSV を書き、元の PNG は変えていない")

print("3回目：印のない PNG を読む")
st, n, lines = run(c2pa_file=src / "plain.png")
show(lines[:2])
check(st == OK and "見つかりませんでした" in lines[0] and "証明しません" in lines[0],
      "印がなくても、真正性は証明しないと出した")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("リンク", {"c2pa_file": src / "link.png"}),
                     ("保存先を選ばずに書き出す", {"c2pa_file": src / "見本.png", "mode": "write"})):
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
# 3rd: missing file argument
st, n, lines = run(mode="preview")
print(f"    ファイルを選んでいない： {lines[0]}")
res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing
      and hashlib.sha256((src / "見本.png").read_bytes()).hexdigest() == before,
      "3 つとも断り、何も書き出さず、元のファイルも変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    rows = [l.split(",") for l in txt.replace("\r\n", "\n").splitlines() if l]
    out = Gimp.Image.new(1200, 360, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 360, "#FFFFFF")
    title = Gimp.TextLayer.new(out, "出自の情報を読む（真正性は証明しない）", font, 28.0, Gimp.Unit.pixel())
    out.insert_layer(title, None, 0)
    title.set_color(Gegl.Color.new("#222222"))
    title.set_offsets(36, 22)
    for y, r in enumerate(rows[:4]):
        top = 96 + y * 60
        if y % 2 == 0:
            gimp_io.add_rect_layer(out, None, "帯", 20, top - 10, 1160, 60, "#F2EFEA")
        for x, v in zip((36, 280, 620), r[:3]):
            t = Gimp.TextLayer.new(out, v or " ", font, 22.0, Gimp.Unit.pixel())
            out.insert_layer(t, None, 0)
            t.set_color(Gegl.Color.new("#333333"))
            t.set_offsets(x, top)
    out.flatten()
    gimp_io.export_image(out, save / "step04-c2pread.png", "png")
    out.delete()
print("GPM-TEST-OK")
