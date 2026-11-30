# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ4-1 Photoshop の .atn を読む）。AI は使わない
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
from gpm_core import atn as T, action as A, gimp_io
PROC = "plug-in-gpm-atn"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("atn")
EVIL = Path("/tmp/gpm-atn-should-not-exist.jpg")
if EVIL.exists():
    EVIL.unlink()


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


print("0回目：環境設定と、テストの .atn（Python で、公開されている形式どおりに組み立てた。Photoshop は使っていない）")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
(src / "塾の仕上げ.atn").write_bytes(T.sample_bytes())
(src / "link.atn").symlink_to(src / "塾の仕上げ.atn")
(src / "fake.atn").write_bytes(b"this is not an action file")
(src / "empty.atn").write_bytes(b"")
print(f"    見本 { (src / '塾の仕上げ.atn').stat().st_size } バイト")
before = hashlib.sha256((src / "塾の仕上げ.atn").read_bytes()).hexdigest()
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：命令の中のパスを、確認せずに開こうとした")
opened = []
doc = T.parse_bytes((src / "塾の仕上げ.atn").read_bytes())
for c in doc["actions"][0]["commands"]:
    T.naive_open_paths(c.get("desc"), opened)
print(f"    開こうとした場所：{opened[0] if opened else 'なし'}")
check(any("gpm-atn-should-not-exist" in p for p in opened), "保存の命令の中に、フォルダの外を指すパスがあった")

print("失敗 2：全部の命令が、GIMP のフィルターに移せると思った")
kinds = [T.classify(c)["kind"] for c in doc["actions"][0]["commands"]]
print(f"    5 つの命令の分類：{'・'.join(kinds)}")
check(kinds.count("filter") == 2 and kinds.count("danger") == 2 and kinds.count("image") == 1,
      "5 つのうち移せるのは 2 つだけで、保存と脚本は移せない")

print("失敗 3：.atn を、実行できる脚本に直そうとした")
print("    公開されている変換のツールの中には、.atn を JavaScript にするものがある")
check("javaScript" in [c["event"] for c in doc["actions"][0]["commands"]],
      "見本の中に、JavaScript の命令が入っていた（実行したら危険）")

print("1回目：見るだけ")
st, n, lines = run(atn_file=src / "塾の仕上げ.atn", output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "何も書き出さなかった")
check(lines[0] == "セット「塾の仕上げ」：アクション 1 個・手順 5 個・移せる 2 個・移さない（危険） 2 個"
      and any("Gaussian Blur" in l and l.startswith("  ○") for l in lines)
      and any("Save As" in l and l.startswith("  ×") for l in lines)
      and any("JavaScript" in l and l.startswith("  ×") for l in lines)
      and any("Image Size" in l and l.startswith("  △") for l in lines),
      "ぼかしと反転は ○、大きさは △、保存と脚本は × と出した")
check(not EVIL.exists(), "保存の命令の中のパスは、開いても書いてもいない")

print("2回目：報告と JSON を書き出す")
st, n, lines = run(atn_file=src / "塾の仕上げ.atn", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
rep = dst / T.REPORT
js = dst / "shiage-A.gpm-action.json"
check(st == OK and n == 2 and rep.is_file() and js.is_file(), "報告の CSV と、移せる手順の JSON を書いた")
rec = A.load_text(js.read_text(encoding="utf-8"))
print(f"    JSON の手順：{' → '.join(s['op'] for s in rec['steps'])}")
check(rec["format"] == A.FORMAT and [s["op"] for s in rec["steps"]] == ["gegl:gaussian-blur", "gegl:invert-gamma"]
      and rec["steps"][0]["values"]["std-dev-x"] == 6.0,
      "JSON はステップ3-1 の形で、ぼかし 6 と反転の 2 手順になった")
check(hashlib.sha256((src / "塾の仕上げ.atn").read_bytes()).hexdigest() == before and not EVIL.exists(),
      "元の .atn は変わらず、危険なパスにも書いていない")

print("3回目：もう 1 回書き出す")
h0 = hashlib.sha256(rep.read_bytes()).hexdigest()
st, n, lines = run(atn_file=src / "塾の仕上げ.atn", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "atn-convert (2).csv").exists() and hashlib.sha256(rep.read_bytes()).hexdigest() == h0,
      "上書きせず、別の名前にした（前の報告は変わっていない）")

print("4回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("リンク", {"atn_file": src / "link.atn"}),
                     ("アクションではないファイル", {"atn_file": src / "fake.atn"}),
                     ("空のファイル", {"atn_file": src / "empty.atn"}),
                     ("保存先を選ばずに書き出す", {"atn_file": src / "塾の仕上げ.atn", "mode": "write"})):
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(res) == 4 and sorted(p.name for p in dst.iterdir()) == listing and not EVIL.exists(),
      "4 つとも断り、何も書き出さず、危険なパスにも書いていない")

if os.environ.get("GPM_SAVE_IMAGES"):
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    txt = (dst / T.REPORT).read_text(encoding="utf-8-sig")
    rows = [l.split(",") for l in txt.replace("\r\n", "\n").splitlines() if l]
    out = Gimp.Image.new(1200, 520, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 520, "#FFFFFF")
    title = Gimp.TextLayer.new(out, "Photoshop のアクションを読む（atn-convert.csv）", font, 34.0, Gimp.Unit.pixel())
    out.insert_layer(title, None, 0)
    title.set_color(Gegl.Color.new("#222222"))
    title.set_offsets(36, 22)
    for y, r in enumerate(rows[:6]):
        top = 96 + y * 68
        if y % 2 == 0:
            gimp_io.add_rect_layer(out, None, "帯", 20, top - 10, 1160, 68, "#F2EFEA")
        cells = (r[1] if y else "アクション", r[2] if y else "順", r[3], r[4], r[5] if len(r) > 5 else "")
        for x, v in zip((36, 200, 250, 620, 820), cells):
            size = next((z for z in (22, 18, 15, 13) if Gimp.text_get_extents_font(v or " ", float(z), font)[1] <= 1170 - x), 13)
            if Gimp.text_get_extents_font(v or " ", float(size), font)[1] > 1170 - x:
                v = v[:28] + "…"
            t = Gimp.TextLayer.new(out, v or " ", font, float(size), Gimp.Unit.pixel())
            out.insert_layer(t, None, 0)
            col = "#333333"
            if y and x == 620:
                col = "#2E7D32" if "移せる" == r[4] else "#C53D43" if "危険" in r[4] else "#B86E00"
            t.set_color(Gegl.Color.new(col))
            t.set_offsets(x, top)
    out.flatten()
    gimp_io.export_image(out, save / "step04-atn.png", "png")
    out.delete()
print("GPM-TEST-OK")
