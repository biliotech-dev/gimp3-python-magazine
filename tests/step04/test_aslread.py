# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-18 スタイルファイルを読む）。AI は使わない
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
from gpm_core import aslread as T, gimp_io
PROC = "plug-in-gpm-aslread"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("aslread")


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


print("0回目：環境設定と、テストの .asl（Python で、公開されている形式どおりに組み立てた。Photoshop は使っていない）")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
(src / "青い重ね.asl").write_bytes(T.sample_bytes())
(src / "link.asl").symlink_to(src / "青い重ね.asl")
(src / "fake.asl").write_bytes(b"this is not a style file")
(src / "empty.asl").write_bytes(b"")
print(f"    見本 { (src / '青い重ね.asl').stat().st_size } バイト")
before = hashlib.sha256((src / "青い重ね.asl").read_bytes()).hexdigest()
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：中身を、確認せずにコードとして実行しようとした")
executed = []
T.naive_eval((src / "青い重ね.asl").read_bytes(), executed)
print(f"    実行しようとした操作：{executed[0]}")
check(executed == ["eval"], "失敗の見本では eval を足した（実際には実行していない）")

print("失敗 2：版が違うファイルを読もうとした")
try:
    T.parse_bytes(b"\x00\x01XXXX")
    vref, vmsg = False, ""
except T.AslError as e:
    vref, vmsg = True, str(e)
print(f"    {vmsg}")
check(vref and "1" in vmsg and "2" in vmsg, "版 1 は扱わずに断った")

print("失敗 3：大きすぎるファイルを読もうとした")
try:
    T.parse_bytes(b"\x00\x02" + b"X" * (T.MAX_BYTES + 1))
    zref, zmsg = False, ""
except T.AslError as e:
    zref, zmsg = True, str(e)
print(f"    {zmsg}")
check(zref and "大きすぎ" in zmsg, "1MB を超えるファイルは断った")

print("1回目：見るだけ")
st, n, lines = run(asl_file=src / "青い重ね.asl", output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()) and "青い重ね" in lines[1] and T.NOTE in lines,
      "見るだけでは、何も書き出さず、スタイル名だけを出した")

print("2回目：報告を書き出す")
st, n, lines = run(asl_file=src / "青い重ね.asl", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")] + lines[:3])
txt = (dst / "asl-read.csv").read_text(encoding="utf-8-sig")
print(f"    報告の先頭：{txt.splitlines()[1] if len(txt.splitlines())>1 else txt[:40]}")
check(st == OK and n == 1 and "青い重ね" in txt and "カラーオーバーレイ" in txt
      and hashlib.sha256((src / "青い重ね.asl").read_bytes()).hexdigest() == before,
      "CSV を書き、元の .asl は変えていない")

print("3回目：同じ場所へ、もう一度書き出す")
st, n, lines = run(asl_file=src / "青い重ね.asl", output_folder=dst, mode="write")
alts = list(dst.glob("asl-read*.csv"))
print(f"    ファイル：{', '.join(p.name for p in alts)}")
check(st == OK and n == 1 and len(alts) == 2, "同じ名前は上書きせず、別のファイルにした")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("リンク", {"asl_file": src / "link.asl"}),
                     ("スタイルではないファイル", {"asl_file": src / "fake.asl"}),
                     ("保存先を選ばずに書き出す", {"asl_file": src / "青い重ね.asl", "mode": "write"})):
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(res) == 3 and sorted(p.name for p in dst.iterdir()) == listing
      and hashlib.sha256((src / "青い重ね.asl").read_bytes()).hexdigest() == before,
      "3 つとも断り、何も書き出さず、元のファイルも変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    rows = [l.split(",") for l in txt.replace("\r\n", "\n").splitlines() if l]
    out = Gimp.Image.new(1200, 360, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 360, "#FFFFFF")
    title = Gimp.TextLayer.new(out, "スタイルファイルから、分かった項目だけを読む（asl-read.csv）", font, 28.0, Gimp.Unit.pixel())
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
    gimp_io.export_image(out, save / "step04-aslread.png", "png")
    out.delete()
print("GPM-TEST-OK")
