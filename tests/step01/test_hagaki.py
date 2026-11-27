# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ1-14 はがきのひな形）
import os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import gimp_io, paper

PROC = "plug-in-gpm-hagaki"
OK = Gimp.PDBStatusType.SUCCESS
GUIDE = "ガイド（書き出さない）"
src, dst = fresh_dirs("hagaki", ["step01/photo_gps.jpg", "step01/rotated.jpg", "step01/not_image.jpg"])
before = digest_dir(src)


def pixels(img):
    w, h = img.get_width(), img.get_height()
    layer = img.get_layers()[0]
    return w, h, layer.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE)


def guides(img):
    out, g = [], img.find_next_guide(0)
    while g:
        out.append((str(img.get_guide_orientation(g)).split(".")[-1].split(" ")[0], img.get_guide_position(g)))
        g = img.find_next_guide(g)
    return out


def phys(path):
    import struct
    b = path.read_bytes()
    i = b.find(b"pHYs")
    return struct.unpack(">IIB", b[i + 4:i + 13]) if i > 0 else None


def run_get(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    return r.index(0), (r.index(1) if r.index(0) == OK else None)


print("0回目：写真なし・縦・300dpi・塗り足し 3mm")
st, img = run_get()
plan = paper.card_plan(False, 300, 3.0, 5.0)
print(f"    画像: {img.get_width()} x {img.get_height()} px／仕上がり {plan.trim}／内側 {plan.safe}")
print("    レイヤー:", [l.get_name() for l in img.get_layers()])
print("    ガイド線:", len(guides(img)), "本")
check(st == OK and (img.get_width(), img.get_height()) == (1251, 1818), "はがき 100x148mm＋まわり 3mm で 1251 x 1818 px")
mm = gimp_io.page_mm(img)
check(abs(mm[0] - 106) < 0.1 and abs(mm[1] - 154) < 0.1, "印刷の大きさは 106 x 154 mm（塗り足しを含む）")
check([l.get_name() for l in img.get_layers()] == [GUIDE, "背景"], "ガイドは別のレイヤー")
check(len(guides(img)) == 8, "仕上がりと内側の、GIMP のガイド線が8本")
img.delete()

print("1回目：仕上がりの大きさで PNG")
st, img = run_get(output_folder=dst)
out = dst / "hagaki-tate-trim.png"
check(st == OK and out.exists(), "hagaki-tate-trim.png を書き出した")
e = load(out)
w, h, data = pixels(e)
print(f"    書き出した PNG: {w} x {h} px／解像度の記録 {phys(out)}")
check((w, h) == (1181, 1748) and phys(out)[:2] == (11811, 11811), "1181 x 1748 px・300dpi（100 x 148 mm）")
check(set(data) == {255}, "ガイドの線は書き出されていない（真っ白）")
check(next(l for l in img.get_layers() if l.get_name() == GUIDE).get_visible(), "作った画像では、ガイドは見えたまま")
e.delete()
img.delete()
st, img = run_get(output_folder=dst)
check((dst / "hagaki-tate-trim (2).png").exists(), "上書きせず「(2)」をつけた")
img.delete()

print("2回目：位置情報つきの写真を、塗り足しまで覆う（PDF・塗り足しを含む）")
d2 = OUT / "hagaki" / "photo"
d2.mkdir()
st, img = run_get(photo_file=src / "photo_gps.jpg", background="#00FF00", export_area="bleed", format="png",
                  output_folder=d2)
png = d2 / "hagaki-tate-bleed.png"
ph = next(l for l in img.get_layers() if l.get_name() == "写真")
ok, px_, py_ = ph.get_offsets()
print(f"    写真のレイヤー: {ph.get_width()} x {ph.get_height()} px・位置 {px_},{py_}")
check(st == OK and png.exists(), "hagaki-tate-bleed.png を書き出した")
check(ph.get_height() == 1818 and ph.get_width() >= 1251 and px_ <= 0, "横長の写真が、塗り足しまで（縦いっぱいに）覆った")
e = load(png)
w, h, data = pixels(e)
green = sum(1 for i in range(0, len(data), 3) if data[i] < 40 and data[i + 1] > 215 and data[i + 2] < 40)
print(f"    書き出した PNG: {w} x {h} px／背景の緑が見えている画素 {green}")
check((w, h) == (1251, 1818) and green == 0, "塗り足しを含む大きさで、ふちまで写真（背景が見えない）")
raw = png.read_bytes()
check(b"GPS" not in raw and b"ExampleCam" not in raw and b"eXIf" not in raw, "PNG に、カメラ名・GPS・EXIF がない")
check(img.get_metadata() is None or not gimp_io.metadata_summary(img).get("gps"), "作った画像にも位置情報がない")
e.delete()
img.delete()
st, img = run_get(photo_file=src / "photo_gps.jpg", export_area="bleed", format="pdf", output_folder=d2)
pdf = d2 / "hagaki-tate-bleed.pdf"
back = load(pdf)
bw, bh = back.get_width() / 300 * 25.4, back.get_height() / 300 * 25.4
print(f"    PDF のページ: {bw:.1f} x {bh:.1f} mm")
check(abs(bw - 106) < 0.3 and abs(bh - 154) < 0.3, "PDF のページは 106 x 154 mm")
check(b"GPS" not in pdf.read_bytes() and b"ExampleCam" not in pdf.read_bytes(), "PDF に、カメラ名・GPS の文字がない")
back.delete()
img.delete()

print("3回目：向きの情報つきの写真を、内側に収める（横向きのはがき）")
st, img = run_get(photo_file=src / "rotated.jpg", photo_fit="contain", orientation="landscape")
ph = next(l for l in img.get_layers() if l.get_name() == "写真")
lp = paper.card_plan(True, 300, 3.0, 5.0)
ok, px_, py_ = ph.get_offsets()
print(f"    画像: {img.get_width()} x {img.get_height()} px／写真: {ph.get_width()} x {ph.get_height()} px・位置 {px_},{py_}")
check((img.get_width(), img.get_height()) == (1818, 1251), "横向きは 1818 x 1251 px")
check(ph.get_height() > ph.get_width(), "写真は、向きの情報どおりに縦長に回してから置いた")
check(px_ >= lp.safe.x and py_ >= lp.safe.y and px_ + ph.get_width() <= lp.safe.x + lp.safe.w
      and py_ + ph.get_height() <= lp.safe.y + lp.safe.h, "写真は、内側の範囲に全部入った")
img.delete()

print("断る場面")
bad = OUT / "hagaki" / "bad"
bad.mkdir()
(src / "link.jpg").symlink_to(src / "photo_gps.jpg")
n_before = len(Gimp.get_images())
for props, why in [(dict(photo_file=src / "link.jpg"), "リンクの写真"),
                   (dict(photo_file=src / "not_image.jpg"), "画像でない中身の .jpg"),
                   (dict(photo_file=src / "nothing.jpg"), "ない写真"),
                   (dict(background="white"), "#RRGGBB でない色")]:
    p = dict(output_folder=bad)
    p.update(props)
    check(run_get(**p)[0] != OK, f"{why}は断った")
check(list(bad.iterdir()) == [] and len(Gimp.get_images()) == n_before, "断ったときは、何も書かず、画像も残さない")
(src / "link.jpg").unlink()
check(digest_dir(src) == before, "元の写真は変わっていない")
for im in Gimp.get_images():
    im.delete()
print("GPM-TEST-OK")
