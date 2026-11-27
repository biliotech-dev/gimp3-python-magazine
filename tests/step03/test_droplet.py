# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-2 ドロップレットを作る）
import json, os, struct, sys, zlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import droplet, droplet_job, gimp_io
from gi.repository import GLib
PROC = "plug-in-gpm-droplet-make"
OK = Gimp.PDBStatusType.SUCCESS
BASE, DST = OUT / "droplets", OUT / "written"
BASE.mkdir(); DST.mkdir()
STAND_IN = sys.executable          # GIMP の場所の代わり（ある実行ファイルなら通る。本当に動かすのは droplet_e2e.py）
def png(path, w=64, h=48):
    rows = b"".join(b"\0" + b"".join(bytes([(x * 4) % 256, (y * 5) % 256, 128]) for x in range(w)) for y in range(h))
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + c(b"IDAT", zlib.compress(rows)) + c(b"IEND", b""))
def act_file(name, steps):
    p = OUT / name
    p.write_text(json.dumps({"format": "gpm-action", "version": 1, "name": "mosaic", "steps": steps}), encoding="utf-8")
    return p
def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    base = dict(droplet_folder=BASE, droplet_name="mosaic", label="モザイク", action_file=GOOD, output_folder=DST,
                gimp_path=STAND_IN)
    base.update(props)
    for k, v in base.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        err = r.index(1)
        return r.index(0), [err.message if isinstance(err, GLib.Error) else str(err)], ""
    return r.index(0), list(r.index(1)), r.index(2)
img = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "背景", 0, 0, 100, 100, "#FFFFFF")
GOOD = act_file("mosaic.gpm-action.json",
                [{"op": "gegl:pixelize", "title": "Pixelize", "opacity": 1.0, "values": {"size-x": 8, "size-y": 8}}])

print("1回目：試し運転")
st, lines, folder = run()
for t in lines:
    print("   ", t)
check(st == OK and folder == "" and list(BASE.iterdir()) == [], "手順を GIMP で確かめ、一覧だけ出した（何も作っていない）")

print("2回目：作る")
st, lines, folder = run(dry_run=False)
print("   ", lines[-2])
D = BASE / folder
check(st == OK and folder == "mosaic-droplet", "mosaic-droplet を作った")
made = sorted(p.name for p in D.iterdir())
print("    中身：", made)
check(os.access(D / "gpm-droplet-run.py", os.X_OK) and (D / "gpm_core" / "droplet_run.py").is_file(),
      "入口に実行の許可。共通部品のコピーもある")
exec_line = [l for l in (D / "mosaic.desktop").read_text(encoding="utf-8").splitlines() if l.startswith("Exec=")][0]
print("   ", exec_line)
check(exec_line.endswith("gpm-droplet-run.py %F"), ".desktop は、落とされたファイルを %F で受け取る")
st, lines, folder = run(dry_run=False)
check(st == OK and folder == "mosaic-droplet (2)", "もう一度作ると「 (2)」。前のフォルダには書かない")

print("3回目：断るもの（どれも、何も作らない）")
before = sorted(p.name for p in BASE.iterdir())
cases = [
    ("名前に大文字と空白", dict(droplet_name="My Droplet")),
    ("GIMP の場所が相対パス", dict(gimp_path="gimp")),
    ("アイコンの名前に改行", dict(label="モザイク\nExec=/bin/sh")),
    ("この GIMP にないフィルター", dict(action_file=act_file("x.gpm-action.json",
                                     [{"op": "gegl:save", "values": {"path": "/tmp/x.png"}}]))),
    ("範囲の外の値", dict(action_file=act_file("y.gpm-action.json",
                                    [{"op": "gegl:pixelize", "values": {"size-x": 0}}]))),
]
for what, props in cases:
    st, lines, folder = run(dry_run=False, **props)
    print(f"    {what}：", lines[0][:90])
    check(st != OK, f"{what}は断った")
check(sorted(p.name for p in BASE.iterdir()) == before, "断ったときは、フォルダを 1 つも作っていない")

print("4回目：ドロップレットの GIMP 側（droplet_job）を、この GIMP で動かす")
IN = OUT / "dropped"
IN.mkdir()
names = ["it's.png", "a b.png", "$HOME.png", "100%.png"]
for n in names:
    png(IN / n)
(IN / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)
before_sha = digest_dir(IN)
job = OUT / "job.json"
result = OUT / "result.json"
job.write_text(json.dumps({"files": [str(IN / n) for n in names + ["broken.png", "a b.png"]], "output": str(DST),
                           "action": str(D / droplet.ACTION_NAME), "export": "png", "quality": 90,
                           "result": str(result)}), encoding="utf-8")
droplet_job.main(str(job))
res = json.loads(result.read_text(encoding="utf-8"))
for r in res:
    print("   ", r["src"], "→", r.get("out") or "×", r.get("error", "")[:60])
check([r.get("out") for r in res[:4]] == names, "変わった名前のファイルも、そのままの名前で書き出した")
check("out" not in res[4] and res[5]["out"] == "a b (2).png", "壊れたファイルは×。同じ名前は「 (2)」")
check(digest_dir(IN) == before_sha, "落とした元の画像は変わっていない")
o = load(DST / "a b.png")
px = [o.get_layers()[0].get_pixel(x, 4).get_rgba()[0] for x in (0, 7, 8)]
print("    書き出した画像の赤（x=0, 7, 8）：", [round(v, 3) for v in px])
check(abs(px[0] - px[1]) < 1e-6 and abs(px[1] - px[2]) > 0.01, "8×8 のモザイクがかかっている")
o.delete()
print("GPM-TEST-OK")
