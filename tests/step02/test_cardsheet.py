# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-22 名刺・カードの面付け）
import os, re, shutil, sys, zlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, imposition

PROC = "plug-in-gpm-cardsheet"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "cardsheet_png"
PNG.mkdir()
PDF = OUT / "cardsheet_out"
PDF.mkdir()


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
        return r.index(0), None, None, r.index(1)
    return r.index(0), r.index(1), list(r.index(3)), r.index(4)


def card(w, h, color="#1E4E8C"):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "背景", 0, 0, w, h, color)
    gimp_io.add_rect_layer(img, None, "帯", 0, round(h * 0.7), w, round(h * 0.3), "#F2C14E")
    return img


def text(img, s, x, y, size, color="#FFFFFF"):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name("Noto Sans CJK JP Regular"), float(size), Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def keep(img, name, width=None):
    d = img.duplicate()
    d.flatten()
    if width and d.get_width() > width:
        d.scale(width, round(d.get_height() * width / d.get_width()))
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def media_box(path):
    """PDF の 1 ページ目の紙の大きさ（pt）。圧縮された中身も開いて探す。"""
    data = Path(path).read_bytes()
    parts = [data] + [zlib.decompress(m.group(1)) for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S)
                      if m.group(1)[:1] == b"x"]
    for part in parts:
        m = re.search(rb"/MediaBox\s*\[\s*([\d.\s-]+)\]", part)
        if m:
            return [float(v) for v in m.group(1).split()]
    raise AssertionError("MediaBox が見つかりません")


def pdf_out(img, path):
    """プラグインと同じ PDF の書き出し（失敗の見本を作るため）。"""
    proc = Gimp.get_pdb().lookup_procedure("file-pdf-export-multi")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_core_object_array("images", [img])
    cfg.set_property("uri", Gio.File.new_for_path(str(path)).get_uri())
    check(proc.run(cfg).index(0) == OK, "（失敗の見本の PDF を書き出せた）")


def show(lines):
    for t in lines:
        print("   ", t)


def digest(img):
    return [(l.get_name(), l.get_visible(), l.get_offsets()[1:]) for l, _ in gimp_io.walk_all_layers(img)]


print("1回目：91×55mm（300dpi で 1075x650px）の名刺を、A4 に並べる（試し運転）")
yoko = card(1075, 650)
text(yoko, "Yamada Hanako", 80, 120, 72)
text(yoko, "Illustration / Design", 80, 230, 40)
before = digest(yoko)
st, prev, lines, pdf = run(yoko)
show(lines)
check(st == OK and "2×5＝10 面" in lines[0] and "左 14.0・右 14.0・上 11.0・下 11.0mm" in lines[0], "A4 に 2×5＝10 面、真ん中に寄せた")
check(pdf == "" and "試し運転" in lines[1], "試し運転なので PDF は作っていない")
check(lines[-2] == imposition.NOTE_PRINT and lines[-1] == imposition.NOTE_SHEET, "100% で印刷すること・台紙の余白のことを書いた")
keep(prev, "step02-cardsheet-a4.png", 600)
prev.delete()

print("2回目（失敗1）：紙の左上の角から並べると、プリンターの余白にかかる")
naive = imposition.plan_naive()
print("    左上から：", imposition.describe(naive))
m5 = imposition.Plan(naive.sheet, naive.card, naive.cols, naive.rows, naive.gap, naive.left, naive.top, naive.slots, 5.0)
bad = imposition.in_printer_margin(m5)
print("    プリンターの余白 5mm にかかるカード：", bad)
good = imposition.make_plan()
print("    真ん中に寄せる：", imposition.describe(good), imposition.in_printer_margin(good))
check(bad == [1, 2, 3, 5, 7, 9] and imposition.in_printer_margin(good) == [], "左上からだと 6 枚がかかる。真ん中に寄せれば 0 枚")

print("3回目（失敗2）：縦長の名刺（55×91mm）を、横長の枠にそのまま入れる")
tate = card(650, 1075, "#2E7D4F")
text(tate, "Sato", 80, 140, 80)
sx, sy = imposition.stretch_naive(650, 1075, 1075, 650)
print(f"    枠いっぱいにのばすと：横 {sx:.2f} 倍・縦 {sy:.2f} 倍")
check(round(sx, 2) == 1.65 and round(sy, 2) == 0.6, "のばすと、横に 1.65 倍・縦に 0.60 倍になってしまう")
st, prev, lines, pdf = run(tate)
show(lines[:2])
check(st == OK and "2×5＝10 面" in lines[0] and "90 度回して" in lines[1], "縦長の絵は 90 度回して、10 面に並べた")
keep(prev, "step02-cardsheet-tate.png", 600)
prev.delete()
st, prev, lines, pdf = run(tate, rotate=False, card_width=55.0, card_height=91.0)
show(lines[:1])
check(st == OK and "3×3＝9 面" in lines[0] and not any("90 度" in t for t in lines), "回さずに 55×91mm の枠にすると 9 面")
check(lines[-2] == imposition.NOTE_NO_BAR, "50mm の線を置けないときは、定規で測るように書いた")
prev.delete()

print("4回目（失敗3）：PDF の紙の大きさが、A4 にならなかった")
W, H = imposition.page_px(good, 350)
raw = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(raw, None, "紙", 0, 0, W, H, "#FFFFFF")
print("    新しい画像の解像度：", [round(v) for v in raw.get_resolution()[1:]])
pdf_out(raw, PDF / "no-resolution.pdf")
raw.delete()
mm = imposition.pdf_page_mm(media_box(PDF / "no-resolution.pdf"))
print(f"    解像度を決めずに 350dpi の大きさ（{W}x{H}px）で書き出すと：{mm[0]}×{mm[1]}mm")
check(mm != (210.0, 297.0), "解像度を決めないと、紙が A4 にならない")
st, prev, lines, pdf = run(yoko, dry_run=False, output_folder=PDF, dpi="350")
prev.delete()
mm = imposition.pdf_page_mm(media_box(PDF / pdf))
print(f"    このツール（350dpi）：{pdf} → {mm[0]}×{mm[1]}mm")
check(st == OK and pdf == "cards.pdf" and mm == (210.0, 297.0), "解像度を 350dpi に決めてから書き出すと、A4（210×297mm）")
st, prev, lines, pdf2 = run(yoko, dry_run=False, output_folder=PDF)
prev.delete()
print("    2 回目：", pdf2, [t for t in lines if t.startswith("書き出し")])
check(pdf2 == "cards (2).pdf" and imposition.pdf_page_mm(media_box(PDF / pdf2)) == (210.0, 297.0),
      "2 回目は「 (2)」をつけて、上書きしない（300dpi でも A4）")

print("5回目：知らせるもの（ふちに近い文字・粗い絵・比の違う絵・プリンターの余白）")
edge = card(1075, 650)
text(edge, "Yamada Hanako", 80, 120, 72)
text(edge, "090-0000-0000", 820, 600, 28, "#000000")
st, prev, lines, pdf = run(edge)
prev.delete()
show([t for t in lines if "ふちから" in t])
check(any("文字「090-0000-0000」は、カードのふちから" in t for t in lines) and not any("Yamada" in t for t in lines),
      "ふちに近い電話番号だけを知らせた")
small = card(430, 260)
square = card(800, 800)
st, prev, l1, pdf = run(small)
prev.delete()
st, prev, l2, pdf = run(square)
prev.delete()
st, prev, l3, pdf = run(yoko, place="manual", margin_left=2.0, margin_top=11.0)
prev.delete()
show([t for t in l1 + l2 + l3 if "dpi です" in t or "比" in t or "プリンターの余白（" in t])
check(any("約 120dpi" in t for t in l1), "430x260px の絵は約 120dpi で粗いと知らせた")
check(any("縦横の比" in t for t in l2), "正方形の絵は、比が違うので白い余白ができると知らせた")
check(any("カード 1・3・5・7・9 が、プリンターの余白" in t for t in l3), "左の余白 2mm では、左の列がプリンターの余白にかかると知らせた")

print("6回目：断るもの")
n_images = len(Gimp.get_images())
st, p, l, err = run(yoko, sheet="b5", card_width=200.0, card_height=200.0)
check(st == ERR, f"紙に入らないカードは断った（{err}）")
st, p, l, err = run(yoko, sheet="a3", card_width=20.0, card_height=20.0)
check(st == ERR, f"100 枚を超える並べ方は断った（{err}）")
link = OUT / "cardsheet_link"
link.symlink_to(PDF)
st, p, l, err = run(yoko, dry_run=False, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(sorted(x.name for x in PDF.iterdir()) == ["cards (2).pdf", "cards.pdf", "no-resolution.pdf"], "断ったときは、何も書いていない")
check(digest(yoko) == before, "元の画像は変わっていない（レイヤーの数・見え方・位置）")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for f in PNG.glob("*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
print("GPM-TEST-OK")
