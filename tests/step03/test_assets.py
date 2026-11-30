# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-25 画像アセットを書き出す）。AI ではない手元の操作だけ
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import assetname, gimp_io, imageinfo
PROC = "plug-in-gpm-assets"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "assets"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def box(img, parent, name, x, y, w, h, color, pos=0):
    l = Gimp.Layer.new(img, name, w, h, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, parent, pos)
    l.set_offsets(x, y)
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    l.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()
    return l


def save_xcf(img, path):
    Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, img, Gio.File.new_for_path(str(path)), None)


def files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def kind(p):
    """書き出したファイルの形式・大きさ・PNG の色の型（2＝RGB、3＝色の表、6＝RGBA）。"""
    info = imageinfo.read_image_info(p)
    ct = p.read_bytes()[25] if info.format == "png" else "-"
    return f"{info.format} {info.width}×{info.height} 色の型 {ct}"


def banner():
    """400×300 の白い画像に、ロゴ（赤い四角）・写真（青い横長）・ボタンのグループ。"""
    img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", 400, 300, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    bg.fill(Gimp.FillType.WHITE)
    box(img, None, "logo.png, 200% logo@2x.png", 20, 20, 60, 40, "#c0392b")
    box(img, None, "100x? thumbs/photo.jpg8, 写真のメモ", 120, 20, 200, 100, "#2e86c1")
    grp = Gimp.GroupLayer.new(img, "buttons.png8")
    img.insert_layer(grp, None, 0)
    box(img, grp, "ボタン1", 20, 200, 80, 30, "#27ae60")
    box(img, grp, "ボタン2", 120, 200, 80, 30, "#f39c12")
    box(img, None, "100x100 thumb.png24", 250, 150, 120, 60, "#8e44ad")
    return img


print("1回目：400×300 の画像（banner.xcf として保存）。レイヤーの名前に書き出しの指示")
IMG = banner()
XCF = BASE / "banner.xcf"
save_xcf(IMG, XCF)
for l in IMG.get_layers():
    print(f"    レイヤー：{l.get_name()}")
st, lines = run(IMG)
for t in lines:
    print("   ", t)
check(st == OK and lines[0].startswith("書き出す予定の画像アセット：5 個") and not (BASE / "banner-assets").exists(),
      "既定は一覧だけ。5 個の予定を出し、フォルダもファイルも作っていない")
st, lines = run(IMG, preview=False)
for t in lines:
    print("   ", t)
OUTD = BASE / "banner-assets"
got = files(OUTD)
print(f"    できたファイル：{got}")
check(st == OK and got == ["buttons.png", "logo.png", "logo@2x.png", "thumb.png", "thumbs/photo.jpg"],
      "保存した画像の横の banner-assets に、5 個を書き出した（thumbs は下のフォルダ）")
for name in got:
    print(f"    {name}：{kind(OUTD / name)}")
check(kind(OUTD / "logo.png") == "png 60×40 色の型 6" and kind(OUTD / "logo@2x.png") == "png 120×80 色の型 6",
      "logo.png は元の大きさ、200% は 2 倍（PNG 32 ビット＝RGBA）")
check(kind(OUTD / "thumbs/photo.jpg") == "jpeg 100×50 色の型 -", "100x? は、幅 100 で縦横の比のまま（JPEG）")
check(kind(OUTD / "buttons.png").endswith("色の型 3") and kind(OUTD / "thumb.png") == "png 100×100 色の型 2",
      "png8 は色の表（256 色まで）、png24 は透明なし（RGB）")
check(any("縦横の比が変わります" in t for t in lines), "100x100 で縦横の比が変わるときは、知らせた")
check([l.get_name() for l in IMG.get_layers()][0] == "100x100 thumb.png24" and len(IMG.get_layers()) == 5,
      "開いている画像のレイヤーは変えていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "ファイルを書くツールなので、メニューは「ファイル」")

print("2回目：もう一度書き出す（同じ名前のファイルがある）")
before = (OUTD / "logo.png").read_bytes()
st, lines = run(IMG, preview=False)
for t in lines[:3]:
    print("   ", t)
check(st == OK and (OUTD / "logo (2).png").exists() and (OUTD / "logo.png").read_bytes() == before,
      "前のファイルは上書きせず、「logo (2).png」にした")
IMG.delete()

print("3回目：断る場面")
img = Gimp.Image.new(200, 200, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(img, "背景", 200, 200, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
img.insert_layer(bg, None, 0)
box(img, None, "logo.png", 10, 10, 40, 40, "#c0392b")
st, lines = run(img)
print("    まだ保存していない画像：", lines[0])
check(st != OK and "保存していない" in lines[0], "まだ保存していない画像は断った")
for name, (x, y) in (("../../evil.png", (10, 60)), ("a:b.png", (60, 60)), ("anim.gif", (110, 60)),
                     ("LOGO.png", (10, 110)), ("100x100foo.png", (60, 110)), ("outside.png", (500, 500))):
    box(img, None, name, x, y, 30, 30, "#555555")
save_xcf(img, BASE / "bad.xcf")
st, lines = run(img, preview=False)
for t in lines:
    print("   ", t)
bad = BASE / "bad-assets"
print(f"    できたファイル：{files(bad)}・フォルダの外の evil.png：{'あり' if (OUT / 'evil.png').exists() or (BASE / 'evil.png').exists() else 'なし'}")
check(st == OK and files(bad) == ["LOGO.png"] and not (OUT / "evil.png").exists() and not (BASE / "evil.png").exists(),
      "書けたのは、上にある LOGO.png だけ。外に出る名前・使えない文字・GIF・同じ名前・空白のない大きさ・キャンバスの外は、理由を出して書かなかった")
img.delete()
link_img = Gimp.Image.new(100, 100, Gimp.ImageBaseType.RGB)
lb = Gimp.Layer.new(link_img, "a.png", 100, 100, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
link_img.insert_layer(lb, None, 0)
save_xcf(link_img, BASE / "lnk.xcf")
elsewhere = BASE / "elsewhere"
elsewhere.mkdir()
(BASE / "lnk-assets").symlink_to(elsewhere)
st, lines = run(link_img, preview=False)
print("    書き出すフォルダがリンク：", lines[0])
check(st != OK and "リンク" in lines[0] and files(elsewhere) == [], "書き出すフォルダがリンクのときは断った（リンク先に書かない）")
link_img.delete()
none_img = Gimp.Image.new(200, 200, Gimp.ImageBaseType.RGB)
nb = Gimp.Layer.new(none_img, "背景", 200, 200, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
none_img.insert_layer(nb, None, 0)
for name, (x, y) in (("100x100 Layer.jpg-90%", (10, 10)), ("1080 x icon.png", (60, 10)), ("photo.png backup", (110, 10)),
                     ("/tmp/a/b/c.png", (10, 60))):
    box(none_img, None, name, x, y, 30, 30, "#555555")
save_xcf(none_img, BASE / "none.xcf")
st, lines = run(none_img, preview=False)
print("    読みきれない名前だけの画像：")
for t in lines:
    print("   ", t)
print(f"    none-assets：{'あり' if (BASE / 'none-assets').exists() else 'なし'}・「1080 x icon.png」というファイル：{'あり' if any(BASE.rglob('1080 x icon.png')) else 'なし'}")
check(st == OK and not (BASE / "none-assets").exists() and not any(BASE.rglob("1080 x icon.png")) and len(lines) == 6,
      "読みきれない名前は、ファイルの名前にせず理由を出した。1 個も書けなかったので、作ったフォルダも消した")
none_img.delete()

print("4回目：一部だけキャンバスからはみ出したレイヤー")
half = Gimp.Image.new(200, 100, Gimp.ImageBaseType.RGB)
hb = Gimp.Layer.new(half, "背景", 200, 100, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
half.insert_layer(hb, None, 0)
box(half, None, "half.png", 150, 50, 100, 100, "#2e86c1")
save_xcf(half, BASE / "half.xcf")
st, lines = run(half, preview=False)
print("   ", lines[1].strip())
print(f"    half.png：{kind(BASE / 'half-assets' / 'half.png')}（200×100 の画像に、100×100 のレイヤーを (150, 50) に置いた）")
check(st == OK and kind(BASE / "half-assets" / "half.png") == "png 50×50 色の型 6", "キャンバスの中の 50×50 だけを書き出した")
half.delete()

print("失敗 1：名前のいちばん後ろの拡張子だけを見た")
name = "120% Delicious.jpg, 42% Delicious.png24"
p = Path(name)
print(f"    名前「{name}」")
print(f"    Path(name).suffix：「{p.suffix}」・stem：「{p.stem}」")
plan, probs = assetname.plan([("L", name)])
print(f"    このツール：{[assetname.describe(a, 0, 0).split('（')[0] + '（' + assetname.describe(a, 0, 0).split('（')[1].split('、')[0] + '）' for _, a in plan]}")
check(len(plan) == 2, "「,」で区切ってから 1 つずつ読むと、2 個とも読めた")

print("失敗 2：フォルダの名前を、そのままつないだ")
base = BASE / "banner-assets"
naive = Path(os.path.normpath(os.path.join(base, "../../evil.png")))
print(f"    os.path.join で「../../evil.png」：{naive.relative_to(OUT.parent)}（テストのフォルダから見た場所）")
print(f"    書き出すフォルダの中か：{'はい' if str(naive).startswith(str(base)) else 'いいえ（外）'}")
print(f"    このツール：{assetname.parse_token('../../evil.png')[1]}")
check(not str(naive).startswith(str(base)) and assetname.parse_token("../../evil.png")[0] is None,
      "そのままつなぐとフォルダの外になる。このツールは書き出さない")

print("失敗 3：大文字と小文字だけが違う名前を、別のファイルとして数えた")
names = ["Logo.png", "logo.png"]
print(f"    そのまま比べると：{len(set(names))} 個・大文字と小文字を同じとみなすと：{len(set(n.casefold() for n in names))} 個")
plan, probs = assetname.plan([("上のロゴ", "Logo.png"), ("下のロゴ", "logo.png")])
print(f"    このツール：{probs[0]}")
check(len(plan) == 1 and "同じ名前" in probs[0], "大文字と小文字だけが違う名前は、上だけを書き出した")

print("記事の画像：元の画像と、書き出したファイルを並べた")
sheet = Gimp.Image.new(780, 360, Gimp.ImageBaseType.RGB)
pb = Gimp.Layer.new(sheet, "紙", 780, 360, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(pb, None, 0)
Gimp.context_push()
Gimp.context_set_foreground(Gegl.Color.new("#eeeeee"))
pb.edit_fill(Gimp.FillType.FOREGROUND)
Gimp.context_pop()
src = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(XCF)))
flat = src.duplicate()
fl = flat.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
c = Gimp.Layer.new_from_drawable(fl, sheet)
sheet.insert_layer(c, None, 0)
c.set_offsets(10, 15)
flat.delete()
src.delete()


def caption(s, x, y):
    t = Gimp.TextLayer.new(sheet, s, Gimp.Font.get_by_name("Sans-serif"), 13.0, Gimp.Unit.pixel())
    sheet.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new("#333333"))
    t.set_offsets(x, y)


caption("banner.xcf（元の画像）", 12, 320)
for name, (x, y) in (("logo.png", (440, 15)), ("logo@2x.png", (540, 15)), ("thumbs/photo.jpg", (440, 130)),
                     ("buttons.png", (580, 130)), ("thumb.png", (440, 220))):
    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, sheet, Gio.File.new_for_path(str(OUTD / name)))
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, y)
    caption(name, x, y + l.get_height() + 3)
shots = OUT / "assets_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-assets.png", "png")
d.delete()
check((shots / "step03-assets.png").exists(), "元の画像と、このツールが書き出したファイルを並べた画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-assets.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-assets.png")
sheet.delete()
print("GPM-TEST-OK")
