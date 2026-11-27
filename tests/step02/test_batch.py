# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-3 一括処理）
import hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io

PROC = "plug-in-gpm-batch"
src, dst = fresh_dirs("batch")
base = src.parent
F = FIXTURES / "step01"
(src / "2025").mkdir()
(src / "2026" / "春").mkdir(parents=True)
(src / "a" / "b" / "c" / "d").mkdir(parents=True)
shutil.copy2(F / "photo_gps.jpg", src / "IMG_0001.jpg")                 # 1200x800
shutil.copy2(F / "gps_altitude_only.jpg", src / "2025" / "IMG_0001.jpg")  # 640x480・同じ名前
shutil.copy2(F / "portrait.png", src / "2026" / "春" / "portrait.png")
shutil.copy2(F / "rotated.jpg", src / "rotated.jpg")
shutil.copy2(F / "square.webp", src / "a" / "b" / "c" / "d" / "deep.webp")
shutil.copy2(F / "bomb.png", src / "bomb.png")
(src / "memo.txt").write_text("メモ")
shutil.copy2(F / "portrait.png", src / ".hidden.png")
(src / ".thumbs").mkdir()
shutil.copy2(F / "portrait.png", src / ".thumbs" / "x.png")
os.symlink("/etc/hostname", src / "link.png")
os.symlink("/etc", src / "linkdir")


def digest_tree(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(folder).rglob("*")) if p.is_file() and not p.is_symlink()}


def recipe(name, data):
    p = base / name
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != Gimp.PDBStatusType.SUCCESS:
        return r.index(0), 0, []
    return r.index(0), r.index(1), list(r.index(2) or [])


def srgb(layer, x, y):
    """(x, y) の色を、ふだん目にする sRGB の 0〜255 で返す（get_rgba() は光の量に比例した値なので使わない）。"""
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))


def white_run(layer, y, start, step):
    """y の行で、start から step 方向に、白が何画素続くか。"""
    n, x = 0, start
    while 0 <= x < layer.get_width():
        if min(srgb(layer, x, y)) < 248:
            break
        n += 1
        x += step
    return n


web = recipe("web.json", {"steps": [{"do": "resize", "long_edge": 600},
                                    {"do": "border", "px": 20, "color": "#FFFFFF"}],
                          "output": {"format": "jpeg", "quality": 90, "suffix": "-web"}})
before = digest_tree(src)

print("1回目：試し運転（最初の値のまま）・サブフォルダにも入る")
st, n, plan = run(input_folder=src, output_folder=dst, recipe_file=web, subfolders=True)
for line in plan:
    print("   ", line)
check(st == Gimp.PDBStatusType.SUCCESS, "試し運転が成功した")
check(n == 4, "処理する予定は 4 件（JPEG 2・PNG 1・回転つき 1）")
check(list(dst.iterdir()) == [], "試し運転では、保存先に何も書いていない")
check("IMG_0001.jpg → IMG_0001-web.jpg（1200x800 → 640x440）" in plan, "縮めて（600x400）から枠 20px で 640x440 の予定")
check("2025/IMG_0001.jpg → 2025/IMG_0001-web.jpg（640x480 → 640x490）" in plan, "同じ名前でも、フォルダを分けて保存する予定")
check(any(l.startswith("bomb.png → NG") for l in plan), "4万×4万の画像は、試し運転の時点で断った")
dry_plan = plan

print("2回目：本番")
st, n, plan = run(input_folder=src, output_folder=dst, recipe_file=web, subfolders=True, dry_run=False)
check(st == Gimp.PDBStatusType.SUCCESS, "本番が成功した")
check(digest_tree(src) == before, "入力のフォルダは（サブフォルダも）1バイトも変わっていない")
rows = read_report(dst / "gpm-batch-report.csv")
result = {r[0]: r for r in rows[1:]}
for r in rows:
    print("   ", r)
check(result["IMG_0001.jpg"][1:] == ["OK", "IMG_0001-web.jpg", "1200x800", "640x440"], "IMG_0001.jpg は 640x440 になった")
check(result["2025/IMG_0001.jpg"][2] == "2025/IMG_0001-web.jpg", "2025 の IMG_0001 は 2025 フォルダに保存した")
check(result["2026/春/portrait.png"][4] == "440x640", "縦長は 400x600 に縮めてから枠で 440x640")
check(result["rotated.jpg"][4] == "490x640", "向きの情報つきの写真は、縦に回してから縮めて枠をつけた（490x640）")
check("rotated.jpg → rotated-web.jpg（600x800 → 490x640）" in dry_plan and result["rotated.jpg"][3:] == ["600x800", "490x640"],
      "試し運転も向きの情報を読み、回転つきの写真の予定（600x800 → 490x640）が本番と同じになった")
check(result[".hidden.png"][1] == "飛ばした" and "隠し" in result[".hidden.png"][2], "「.」で始まるファイルは、理由をつけて飛ばした")
check(result[".thumbs/"][1] == "飛ばした" and not (dst / ".thumbs").exists(), "「.」で始まるフォルダには入らず、理由をつけて飛ばした")
check(result["link.png"][1] == "飛ばした" and result["linkdir"][1] == "飛ばした", "ファイルのリンクも、フォルダのリンクも飛ばした")
check(result["a/b/c/d/"][1] == "飛ばした", "4 階層めのフォルダには入らなかった")
check(result["memo.txt"][1] == "飛ばした", "画像でないファイルは飛ばした")
check(result["bomb.png"][1] == "NG" and "上限" in result["bomb.png"][2], "4万×4万の画像は、開く前に断った")
check(not any(p.is_symlink() for p in dst.rglob("*")), "保存先にリンクは作っていない")
a = load(dst / "IMG_0001-web.jpg")
b = load(dst / "2025" / "IMG_0001-web.jpg")
check((a.get_width(), a.get_height()) == (640, 440) and (b.get_width(), b.get_height()) == (640, 490),
      "同じ名前の 2 枚が、どちらも残っている（640x440 と 640x490）")
la = a.get_layers()[0]
edge = white_run(la, 220, 0, 1)
print(f"    左の白い枠の幅：{edge}px")
check(19 <= edge <= 22, "白い枠が 20px くらいある（JPEG なので境目が少しにじむ）")
s = gimp_io.metadata_summary(a)
check(not s["gps"] and not s["camera"] and not s["datetime"], "撮影場所・カメラ・日時が残っていない")
a.delete()
b.delete()

print("3回目：保存先を入力の中にした（失敗談1）")
inner = src / "out"
inner.mkdir()
before2 = digest_tree(src)
st, n, plan = run(input_folder=src, output_folder=inner, recipe_file=web, subfolders=True, dry_run=False)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "保存先が入力の中なら、何もせずに止まった")
check(digest_tree(src) == before2 and list(inner.iterdir()) == [], "入力のフォルダは変わっていない")
inner.rmdir()
st, n, plan = run(input_folder=src / "2025", output_folder=src.parent, recipe_file=web, dry_run=False)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "入力が保存先の中にあるときも止まった")

print("4回目：手順の順番（失敗談3）")
order_dir = base / "order"
order_dir.mkdir()
for name, steps in (("frame-first", [{"do": "border", "px": 20}, {"do": "resize", "long_edge": 600}]),
                    ("resize-first", [{"do": "resize", "long_edge": 600}, {"do": "border", "px": 20}])):
    r = recipe(name + ".json", {"steps": steps, "output": {"format": "png", "suffix": "-" + name}})
    st, n, plan = run(input_folder=src, output_folder=order_dir, recipe_file=r, dry_run=False)
    check(st == Gimp.PDBStatusType.SUCCESS, f"{name} が成功した")
f1 = load(order_dir / "IMG_0001-frame-first.png")
f2 = load(order_dir / "IMG_0001-resize-first.png")
w1 = white_run(f1.get_layers()[0], f1.get_height() // 2, 0, 1)
w2 = white_run(f2.get_layers()[0], f2.get_height() // 2, 0, 1)
print(f"    枠 → 縮める：{f1.get_width()}x{f1.get_height()}・枠の幅 {w1}px")
print(f"    縮める → 枠：{f2.get_width()}x{f2.get_height()}・枠の幅 {w2}px")
check((f1.get_width(), f1.get_height()) == (600, 406) and 9 <= w1 <= 10, "枠を先につけると、枠も縮んで 10px 弱になった")
check((f2.get_width(), f2.get_height()) == (640, 440) and w2 == 20, "縮めてから枠をつけると、ちょうど 20px")
f1.delete()
f2.delete()

print("5回目：白黒＋明るさ（PNG）")
gray_dir = base / "gray"
gray_dir.mkdir()
g = recipe("gray.json", {"steps": [{"do": "grayscale"}, {"do": "adjust", "kind": "brightness", "strength": 10}],
                         "output": {"format": "png"}})
st, n, plan = run(input_folder=src, output_folder=gray_dir, recipe_file=g, dry_run=False)
check(st == Gimp.PDBStatusType.SUCCESS and n == 2, "白黒が成功した（サブフォルダに入らないので 2 件）")
img = load(gray_dir / "IMG_0001.png")
p = srgb(img.get_layers()[0], 600, 400)
check(p[0] == p[1] == p[2], "赤・緑・青が同じ（白黒になった）")
check(not (gray_dir / "2025").exists(), "サブフォルダに入らないときは、サブフォルダを作らない")
img.delete()

print("6回目：レシピの間違い")
bad = {"知らない項目": {"steps": [{"do": "resize", "long_egde": 600}], "output": {"format": "png"}},
       "知らない手順": {"steps": [{"do": "__import__('os')"}], "output": {"format": "png"}},
       "品質 0": {"steps": [{"do": "grayscale"}], "output": {"format": "jpeg", "quality": 0}},
       "手順なし": {"steps": [], "output": {"format": "png"}}}
for label, data in bad.items():
    r = recipe("bad.json", data)
    st, n, plan = run(input_folder=src, output_folder=base / "gray", recipe_file=r, dry_run=False)
    check(st == Gimp.PDBStatusType.EXECUTION_ERROR, f"{label}のレシピは断った")
(base / "dup.json").write_text('{"steps":[{"do":"grayscale"}],"output":{"format":"png"},"output":{"format":"jpeg"}}')
st, n, plan = run(input_folder=src, output_folder=base / "gray", recipe_file=base / "dup.json", dry_run=False)
check(st == Gimp.PDBStatusType.EXECUTION_ERROR, "同じ項目の 2 回書きは断った")
check(sorted(p.name for p in gray_dir.iterdir()) == ["IMG_0001.png", "gpm-batch-report.csv", "rotated.png"],
      "断ったときは、保存先に何も足していない")

print("7回目：同じ保存先にもう一度")
st, n, plan = run(input_folder=src, output_folder=dst, recipe_file=web, subfolders=True, dry_run=False)
check((dst / "IMG_0001-web (2).jpg").exists() and (dst / "2025" / "IMG_0001-web (2).jpg").exists(),
      "同じ名前があるときは「(2)」をつけ、上書きしなかった")
check((dst / "gpm-batch-report (2).csv").exists(), "結果の一覧も上書きしなかった")
print("GPM-TEST-OK")
