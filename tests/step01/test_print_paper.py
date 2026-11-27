# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-13 プリント素材）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, paper

PROC = "plug-in-gpm-print-paper"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("print-paper", ["step01/photo_gps.jpg"])
photo = load(src / "photo_gps.jpg")          # 開いている画像が変わらないことを見るため
n_images = len(Gimp.get_images())


def row(img, y):
    """1行ぶんの画素の明るさ（R'G'B' の平均。白は 255）。"""
    w = img.get_width()
    layer = img.get_layers()[0]
    d = layer.get_buffer().get(Gegl.Rectangle.new(0, y, w, 1), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
    return [sum(d[i * 3:i * 3 + 3]) // 3 for i in range(w)]


def col(img, x):
    h = img.get_height()
    layer = img.get_layers()[0]
    d = layer.get_buffer().get(Gegl.Rectangle.new(x, 0, 1, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)
    return [sum(d[i * 3:i * 3 + 3]) // 3 for i in range(h)]


def runs(values, dark=200):
    """白くないところの「かたまり」を (始まり, 長さ) で返す。"""
    out, start = [], None
    for i, v in enumerate(values + [255]):
        if v < dark and start is None:
            start = i
        elif v >= dark and start is not None:
            out.append((start, i - start))
            start = None
    return out


def phys(path):
    import struct
    b = path.read_bytes()
    i = b.find(b"pHYs")
    return struct.unpack(">IIB", b[i + 4:i + 13]) if i > 0 else None


print("0回目：作った画像を、呼んだ側で受け取る（A4・方眼5mm・300dpi）")
proc = Gimp.get_pdb().lookup_procedure(PROC)
cfg = proc.create_config()
cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
result = proc.run(cfg)
made = result.index(1)
mm = gimp_io.page_mm(made)
print(f"    画像: {made.get_width()} x {made.get_height()} px／解像度 {made.get_resolution()[1]:g} dpi"
      f"／印刷の大きさ {mm[0]:.1f} x {mm[1]:.1f} mm")
print("    レイヤー:", [l.get_name() for l in made.get_layers()])
check(result.index(0) == OK and (made.get_width(), made.get_height()) == (2480, 3508), "A4・300dpi は 2480 x 3508 px")
check(abs(mm[0] - 210) < 0.1 and abs(mm[1] - 297) < 0.1, "印刷すると 210 x 297 mm（解像度が記録された）")
check([l.get_name() for l in made.get_layers()] == ["線：方眼", "紙"], "線と紙が別のレイヤー")
made.delete()

print("1回目：PDF に書き出す")
st = run_proc(PROC, output_folder=dst)
pdf = dst / "print-grid-a4.pdf"
check(st == OK and pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-", "print-grid-a4.pdf を書き出した")
back = load(pdf)                              # GIMP は PDF を 300dpi で開く（3.2.8 で確認）
bw, bh = back.get_width() / 300 * 25.4, back.get_height() / 300 * 25.4
print(f"    PDF を 300dpi で開いた大きさ: {back.get_width()} x {back.get_height()} px（{bw:.1f} x {bh:.1f} mm）")
check(abs(bw - 210) < 0.3 and abs(bh - 297) < 0.3, "PDF のページは A4（210 x 297 mm。開くときの丸めで 1〜2px 違う）")
back.delete()
st = run_proc(PROC, output_folder=dst)
check((dst / "print-grid-a4 (2).pdf").exists(), "上書きせず「(2)」をつけた")

print("2回目：150dpi の方眼を PNG で。最後の線の位置")
d2 = OUT / "print-paper" / "png150"
d2.mkdir()
st = run_proc(PROC, dpi=150, format="png", output_folder=d2)
png = d2 / "print-grid-a4.png"
check(st == OK and png.exists(), "print-grid-a4.png を書き出した")
print("    PNG の解像度の記録（1m あたりの画素）:", phys(png))
check(phys(png)[:2] == (5906, 5906), "PNG にも 150dpi が記録された")
sheet = paper.grid_sheet("a4", False, 150, 10.0, 5.0, 0.2, 0)
x0 = (210 - sheet.columns * 5) / 2
img = load(png)
xs = [s + n // 2 for s, n in runs(row(img, sheet.area.y + 10))]
naive = paper.px(x0, 150) + round(5 * 150 / 25.4) * sheet.columns
print(f"    縦の線: {len(xs)} 本／最初 {xs[0]} px・最後 {xs[-1]} px"
      f"（mm から毎回計算 {paper.px(x0 + sheet.columns * 5, 150)} px／1マスずつ丸めて足すと {naive} px）")
check(len(xs) == sheet.columns + 1, "縦の線の数はマスの数＋1")
check(abs(xs[-1] - paper.px(x0 + sheet.columns * 5, 150)) <= 1, "最後の線も、mm から計算した位置にある（誤差をためていない）")
ys = [s + n // 2 for s, n in runs(col(img, sheet.area.x + 10))]
total_mm = (ys[-1] - ys[0]) / 150 * 25.4
print(f"    横の線: {len(ys)} 本／最初から最後まで {total_mm:.1f} mm（{sheet.rows} マス × 5mm = {sheet.rows * 5} mm）")
check(abs(total_mm - sheet.rows * 5) < 0.3, "縦の長さも、マスの数 × 5mm")
img.delete()

print("3回目：太い線（2本ごと）")
d3 = OUT / "print-paper" / "bold"
d3.mkdir()
run_proc(PROC, bold_every=2, line_mm=0.2, format="png", output_folder=d3)
img = load(d3 / "print-grid-a4.png")
s3 = paper.grid_sheet("a4", False, 300, 10.0, 5.0, 0.2, 2)
widths = [n for s, n in runs(row(img, s3.area.y + 30))]
print("    線の太さ（px）:", widths[:6])
check(widths[0] == widths[2] == paper.line_px(0.4, 300) and widths[1] == paper.line_px(0.2, 300),
      "2本ごとに、倍の太さ（0.4mm）の線。0.2mm は 2px、0.4mm は 5px（mm から丸める）")
img.delete()

print("4回目：原稿用紙風（A4 横）")
d4 = OUT / "print-paper" / "genkou"
d4.mkdir()
run_proc(PROC, kind="genkou", orientation="landscape", format="png", output_folder=d4)
img = load(d4 / "print-genkou-a4-yoko.png")
g = paper.genkou_sheet("a4", True, 300, 10.0, 0.2)
cell = paper.genkou_cell_mm(297, 210, 10.0)
v = runs(row(img, g.area.y + paper.px(cell / 2, 300)))
total_w = 20 * cell * (1 + paper.GENKOU_GAP) + cell * paper.GENKOU_CENTER
h = runs(col(img, paper.px((297 - total_w) / 2 + cell * paper.GENKOU_GAP / 2 + cell / 2, 300)))  # 左はしの行の真ん中
print(f"    1マス {cell:.2f} mm／横に見た線 {len(v)} 本／縦に見た線 {len(h)} 本")
check((img.get_width(), img.get_height()) == (3508, 2480), "横向きの A4")
check(len(v) == 20 * 2 + 2 + 2, "20行ぶんの左右の線＋外枠2本＋柱の2本")
check(len(h) == 21, "1行は20マス（線は21本）")
img.delete()

print("5回目：マス目（15mm・十字の点線）と罫線（B5・8mm）")
d5 = OUT / "print-paper" / "masu"
d5.mkdir()
run_proc(PROC, kind="masu", step_mm=15.0, format="png", output_folder=d5)
img = load(d5 / "print-masu-a4.png")
m = paper.masu_sheet("a4", False, 300, 10.0, 15.0, 0.2)
x_mid = paper.px((210 - m.columns * 15) / 2 + 7.5, 300)
dots = runs(col(img, x_mid))
print(f"    マス {m.columns}×{m.rows}／マスの真ん中を縦に見たかたまり {len(dots)} 個")
check(len(dots) > m.rows * 3, "マスの真ん中に、点線がある")
img.delete()
run_proc(PROC, kind="ruled", paper="b5", step_mm=8.0, margin_mm=15.0, format="png", output_folder=d5)
img = load(d5 / "print-ruled-b5.png")
r = paper.ruled_sheet("b5", False, 300, 15.0, 8.0, 0.2)
lines = runs(col(img, img.get_width() // 2))
print(f"    罫線 {len(lines)} 本（{r.rows} 行）／B5 は {img.get_width()} x {img.get_height()} px")
check(len(lines) == r.rows + 1 and runs(row(img, lines[0][0]))[0][0] == paper.px(15, 300) - 1,
      "罫線は行の数＋1本で、左の余白 15mm から始まる")
img.delete()

print("断る場面")
bad = OUT / "print-paper" / "bad"
bad.mkdir()
n_before = len(Gimp.get_images())
for props, why in [(dict(kind="masu", paper="a3", dpi=600, step_mm=3.0), "線が多すぎる指定（A3・600dpi・3mm のマス目）"),
                   (dict(color="blue"), "#RRGGBB でない色")]:
    p = dict(output_folder=bad)
    p.update(props)
    check(run_proc(PROC, **p) != OK, f"{why}は断った")
check(list(bad.iterdir()) == [] and len(Gimp.get_images()) == n_before, "断ったときは、何も書かず、画像も残さない")
check((photo.get_width(), photo.get_height()) == (1200, 800) and len(photo.get_layers()) == 1,
      "開いている画像は変わっていない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
