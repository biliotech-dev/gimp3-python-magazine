# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-48 服のサイズ表と採寸図）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib
from gpm_core import gimp_io, sizechart as S

PROC = "plug-in-gpm-sizechart"
OK = Gimp.PDBStatusType.SUCCESS
JP = "Noto Sans CJK JP Regular"
src, dst = fresh_dirs("sizechart")
base = src.parent
CSV = "サイズ,着丈,身幅,肩幅,袖丈\nS,66,49,44,19\nM,70,52,47,20.5\nL,74,55,50,21\nXL,７８,58cm,53,-\n"
shirt = src / "tshirt.csv"
shirt.write_bytes(b"\xef\xbb\xbf" + CSV.encode("utf-8"))          # Excel の「CSV UTF-8」は BOM つき
pants = src / "pants.csv"
pants.write_text("サイズ,ウエスト,ヒップ,股上,股下,裾幅\n76,76,98,28,78,18\n82,82,102,29,79,19\n", encoding="utf-8")


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), "", [r.index(1).message if isinstance(r.index(1), GLib.Error) else str(r.index(1))]
    return OK, r.index(1), list(r.index(2) or [])


def show(lines):
    for line in lines:
        print("   ", line)


def count(img, x0, y0, x1, y1, test):
    layer = img.get_layers()[0]
    return sum(1 for y in range(y0, y1, 2) for x in range(x0, x1, 2) if test(layer.get_pixel(x, y).get_rgba()))


# get_rgba() は直線の値：#1565c0 は (0.01, 0.13, 0.53)、#fff3c4 は (1.0, 0.90, 0.55) くらい
blue = lambda c: c[2] > 0.4 and c[0] < 0.05 and 0.08 < c[1] < 0.2
yellow = lambda c: c[0] > 0.95 and 0.85 < c[1] < 0.93 and 0.5 < c[2] < 0.6

print("失敗 1：Excel の「CSV UTF-8」を、そのまま UTF-8 で読んだ")
head = shirt.read_text(encoding="utf-8").splitlines()[0].split(",")[0]
print(f"    1 行目の最初の欄：{head!r}（{len(head)} 文字）")
check(head != "サイズ" and head.startswith("\ufeff"), "先頭の BOM（U+FEFF）が残り、「サイズ」の見出しと一致しなかった")

print("失敗 2：数を float() にそのまま渡した")
vals = {s: S.value_naive(s) for s in ("nan", "1e3", "inf")}
print(f"    {vals}")
check(vals["1e3"] == 1000.0 and vals["nan"] != vals["nan"] and vals["inf"] > 1e308,
      "nan・1e3（1000cm）・inf が、どれも数として通った")

print("失敗 3：表の列の幅を 120px に決め打ちした")
font = Gimp.Font.get_by_name(JP)
wid = {s: Gimp.text_get_extents_font(s, 28.0, font)[1] for s in ("サイズ", "ウエスト", "76")}
print(f"    28px の文字の幅：{wid}・左右のすき間 {S.PAD}px ずつ")
check(wid["ウエスト"] + 2 * S.PAD > 120, "「ウエスト」は 120px の列に入らず、となりの列にはみ出す")

print("1回目：見るだけ（最初の値）")
r, f, plan = run(table_file=shirt, output_folder=dst)
show(plan)
check(r == OK and f == "" and list(dst.iterdir()) == [], "成功し、何も書いていない")
check(plan[0] == "Tシャツ・4 サイズ（S・M・L・XL）・寸法 4 個（cm）" and plan[3].startswith("★L：")
      and plan[4] == "・XL：着丈 78　身幅 58　肩幅 53　袖丈 －", "BOM を外して読み、全角の数と cm を直し、空のサイズは真ん中の L")

print("2回目：書き出す（M のサイズ）")
r, f, plan = run(table_file=shirt, output_folder=dst, size="M", mode="write", name="Tシャツ")
show(plan[-2:])
img = load(dst / f)
W, H = img.get_width(), img.get_height()
check(r == OK and f == "Tシャツ.png" and (W, H) == S.canvas_size(S.parse_table(CSV, "tshirt"))[:2],
      "「Tシャツ.png」を、表の行の数に合わせた高さで書いた")
ox, oy = (W - 900) // 2, S.TITLE_H
n_sleeve = count(img, ox + 590, oy + 150, ox + 710, oy + 270, blue)
n_body = count(img, ox + 230, oy + 395, ox + 570, oy + 405, blue)
print(f"    寸法の線の青い点：袖丈のあたり {n_sleeve}・身幅の線 {n_body}")
check(n_sleeve > 30 and n_body > 100, "採寸図に、身幅と袖丈の寸法の線を描いた")
top = S.canvas_size(S.parse_table(CSV, "tshirt"))[2]
rows = [count(img, 300, top + S.ROW_H * i + 4, 900, top + S.ROW_H * i + 8, yellow) for i in range(1, 5)]
print(f"    表の行ごとの黄色の点（S・M・L・XL）：{rows}")
check(rows[1] > 100 and rows[0] == rows[2] == rows[3] == 0, "表では M の行だけに色をつけた")
shots = OUT / "sizechart_img"
shots.mkdir()
img.scale(600, round(H * 600 / W))
gimp_io.export_image(img, shots / "step03-sizechart.png", "png")
img.delete()

print("3回目：同じ名前でもう一度")
r, f2, plan = run(table_file=shirt, output_folder=dst, size="M", mode="write", name="Tシャツ")
print(f"    書いたファイル：{f2}")
check(r == OK and f2 == "Tシャツ (2).png" and sorted(p.name for p in dst.iterdir()) == ["Tシャツ (2).png", "Tシャツ.png"],
      "前のファイルは上書きせず、「Tシャツ (2).png」にした")

print("4回目：パンツ")
r, f3, plan = run(table_file=pants, garment="pants", output_folder=dst, mode="write", name="パンツ")
show(plan[:1] + plan[-2:])
check(r == OK and plan[-2] == "図に書くサイズ：82（ウエスト 82・ヒップ 102・股上 29・股下 79・裾幅 19）", "パンツの 5 つの寸法を書いた")

print("5回目：断る場面")
bad = base / "bad.csv"
cases = (("Shift_JIS", "サイズ,着丈\nS,66\n".encode("cp932")), ("nan", "サイズ,着丈\nS,nan\n".encode()),
         ("1e3", "サイズ,着丈\nS,1e3\n".encode()), ("服にない寸法", "サイズ,ウエスト\nS,70\n".encode()),
         ("欄の数", "サイズ,着丈,身幅\nS,66\n".encode()),
         ("タブ区切り", "サイズ\t着丈\nS\t66\n".encode()))
res = []
for what, body in cases:
    bad.write_bytes(body)
    r, f, msg = run(table_file=bad, output_folder=dst, mode="write")
    print(f"    {what}： {msg[0]}")
    res.append(r != OK)
r, f, msg = run(table_file=shirt, output_folder=dst, size="3L", mode="write")
print(f"    表にないサイズ： {msg[0]}")
res.append(r != OK)
check(all(res) and len(list(dst.iterdir())) == 3, "7 つとも断り、何も書かなかった")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-sizechart.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-sizechart.png")
print("GPM-TEST-OK")
