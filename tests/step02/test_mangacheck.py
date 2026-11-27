# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-14 漫画の原稿の 2 階調チェック）
import csv, hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, mangacheck

PROC = "plug-in-gpm-mangacheck"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "manga"
PNG.mkdir()
SRC = FIXTURES / "step02" / "manga"


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), None, r.index(1)
    return r.index(0), [r.index(i) for i in range(1, 6)], None


def px(layer, x, y):
    return tuple(layer.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def save_part(img, name, x, y, w, h, zoom=1):
    """記事の画像（一部を切り出して保存。zoom 倍に、ぼかさず広げる）。"""
    d = img.duplicate()
    d.flatten()
    d.crop(w, h, x, y)
    if zoom > 1:
        Gimp.context_push()
        Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)
        d.scale(w * zoom, h * zoom)
        Gimp.context_pop()
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


pages = {}
for n in ("p01", "p02", "p03", "p04"):
    pages[n], _ = gimp_io.open_checked(SRC / f"{n}.png")
before = {n: (digest(i), len(i.get_layers())) for n, i in pages.items()}

print("1回目：1 ページずつ調べる（幅 0）")
res = {}
for n, img in pages.items():
    st, r, err = run(img)
    res[n] = r
    print(f"    {n}（{img.get_base_type().value_nick}）：{r[3][0]}")
    for t in r[3][1:-1]:
        print(f"        {t}")
check(res["p01"][1] == 0 and res["p01"][2] == 0, "p01（1 ビット）は白と黒だけ")
check(res["p04"][1] == 0 and res["p04"][2] == 0, "p04（グレースケール保存でも 0 と 255 だけ）は白と黒だけ")
check(res["p02"][1] == 72309 and res["p02"][2] == 0, "p02 はグレーが 72,309 画素")
check(res["p03"][1] == 0 and res["p03"][2] == 256, "p03 は色が 256 画素（赤い印 16x16）")
check(any("350dpi" in t for t in res["p03"][3]), "p03 は 350dpi なので、600・1200dpi の目安を知らせた")
check(all("直していません" in r[3][-1] for r in res.values()), "どのページも、直していない")
m2 = res["p02"][0]
check([l.get_name() for l in m2.get_layers()] == ["印（グレー・色のあるところ）", "原稿（コピー）"],
      "印は別のレイヤー。原稿はコピー")
mark = m2.get_layers()[0]
print(f"    p02 の印：四角の左の外 {px(mark, 185, 1100)}／四角の中 {px(mark, 350, 1100)}")
check(px(mark, 185, 1100)[:3] == (255, 23, 68), "グレーの四角のまわりに赤い枠")
check(px(mark, 350, 1100)[3] == 0, "枠の内側は透明（原稿が見える）")
save_part(m2, "step02-manga-p02-marks.png", 120, 80, 1000, 1180)
save_part(pages["p02"], "step02-manga-p02-edge.png", 744, 255, 24, 24, zoom=16)

print("2回目：ほぼ黒・ほぼ白とみなす幅を変える（p02）")
for tol in (0, 16, 32):
    st, r, err = run(pages["p02"], tolerance=tol)
    print(f"    幅 {tol:>2}：グレー {r[1]:,} 画素")
    if tol == 32:
        check(r[1] >= 60501, "幅 32 でも、128 で塗った四角（300x200 の 60,501 画素）は残る")
    r[0].delete()

print("3回目：白と黒だけのページを縮めると")
small = pages["p01"].duplicate()
small.scale(1000, 1417)
st, r, err = run(small)
print("   ", r[3][0])
check(r[1] > 0, "1 ビットのページでも、縮めるとグレーができる")
save_part(r[0], "step02-manga-scaled-marks.png", 40, 40, 900, 420)
r[0].delete()
small.delete()

print("4回目：フォルダをまとめて調べる")
out = OUT / "manga_out"
out.mkdir()
st, r, err = run(pages["p01"], input_folder=SRC, output_folder=out)
for t in r[3]:
    print("   ", t)
with open(out / "manga-check.csv", encoding="utf-8-sig") as f:
    rows = list(csv.reader(f))
for row in rows:
    print("    " + ",".join(row))
check(rows[0] == mangacheck.REPORT_HEADER, "一覧の見出し")
got = {row[0]: row[1] for row in rows[1:]}
check(got == {"p01.png": "白と黒だけ", "p02.png": "グレーがある", "p03.png": "色がある", "p04.png": "白と黒だけ",
              "p06.png": "読めない", "p05.jpg": "飛ばした"}, "6 ファイルの結果（JPEG は飛ばし、切れた PNG は読めない）")
check(sorted(p.name for p in out.iterdir()) == ["manga-check.csv", "p02-check.png", "p03-check.png"],
      "印の画像は、問題のあったページだけ")
st, r, err = run(pages["p01"], input_folder=SRC, output_folder=out)
check(list(r[4]) == ["manga-check (2).csv", "p02-check (2).png", "p03-check (2).png"], "もう一度でも上書きしない")

print("5回目：断るもの")
st, r, err = run(pages["p01"], input_folder=SRC, output_folder=SRC)
check(st == ERR, f"入力と保存先が同じフォルダは断った（{err}）")
st, r, err = run(pages["p01"], input_folder=SRC)
check(st == ERR, f"保存先を選ばないと断った（{err}）")
evil = OUT / "manga_evil"
evil.mkdir()
(evil / "=cmd.png").write_bytes((SRC / "p02.png").read_bytes())
out2 = OUT / "manga_out2"
out2.mkdir()
st, r, err = run(pages["p01"], input_folder=evil, output_folder=out2)
cell = open(out2 / "manga-check.csv", encoding="utf-8-sig").read().splitlines()[1].split(",")[0]
print(f"    「=cmd.png」の一覧のセル：{cell}")
check(cell == "'=cmd.png", "= で始まる名前は、先頭に ' をつけた（式として動かない）")
check(all((digest(i), len(i.get_layers())) == before[n] for n, i in pages.items()), "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
