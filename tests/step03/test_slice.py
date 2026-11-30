# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-26 ガイドで切って HTML に書き出す）。AI ではない手元の操作だけ
import os, re, shutil, sys
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, imageinfo, slicehtml
PROC = "plug-in-gpm-slice"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "slice"
shutil.rmtree(BASE, ignore_errors=True)
BASE.mkdir(parents=True)


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def fill_rect(img, layer, x, y, w, h, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    img.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, w, h)
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.Selection.none(img)
    Gimp.context_pop()


def banner(name="banner"):
    """400×300：上に濃い青の帯（ロゴの場所）、左下に写真の場所（緑）、右下にボタン（オレンジ）。"""
    img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(img, "絵", 400, 300, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(l, None, 0)
    l.fill(Gimp.FillType.WHITE)
    fill_rect(img, l, 0, 0, 400, 100, "#1f3a5f")
    fill_rect(img, l, 20, 20, 110, 60, "#f4d03f")
    fill_rect(img, l, 20, 120, 220, 160, "#27ae60")
    fill_rect(img, l, 270, 190, 110, 50, "#e67e22")
    img.set_file(Gio.File.new_for_path(str(BASE / f"{name}.xcf")))
    return img


def pixels(img):
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    px = bytes(m.get_buffer().get(Gegl.Rectangle.new(0, 0, d.get_width(), d.get_height()), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
    d.delete()
    return px


print("1回目：400×300 の画像に、縦のガイド x=150・250、横のガイド y=100 を引いて、PNG で書き出す")
IMG = banner()
for x in (150, 250):
    IMG.add_vguide(x)
IMG.add_hguide(100)
st, lines = run(IMG, output_folder=BASE)
for t in lines:
    print("   ", t)
WEB = BASE / "banner-web"
got = sorted(str(p.relative_to(WEB)) for p in WEB.rglob("*") if p.is_file())
print(f"    できたファイル：{got}")
check(st == OK and got == ["images/banner_r01_c01.png", "images/banner_r01_c02.png", "images/banner_r01_c03.png",
                           "images/banner_r02_c01.png", "images/banner_r02_c02.png", "images/banner_r02_c03.png", "index.html"],
      "選んだフォルダの中に banner-web を作り、6 枚の画像と index.html を書いた")
sizes = [f"{imageinfo.read_image_info(WEB / g).width}×{imageinfo.read_image_info(WEB / g).height}" for g in got[:-1]]
print(f"    大きさ（上の行の左から）：{'・'.join(sizes)}")
check(sizes == ["150×100", "100×100", "150×100", "150×200", "100×200", "150×200"], "ガイドの位置どおりの大きさに切った")
again = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
for g in got[:-1]:
    r, c = map(int, re.findall(r"_r(\d+)_c(\d+)", g)[0])
    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, again, Gio.File.new_for_path(str(WEB / g)))
    again.insert_layer(l, None, 0)
    l.set_offsets((0, 150, 250)[c - 1], (0, 100)[r - 1])
same = pixels(again) == pixels(IMG)
print(f"    切った画像を元の場所に並べ直すと、元の画像と画素まで同じか：{'同じ' if same else 'ちがう'}")
check(same, "並べ直すと元の画像と画素まで同じ（すき間も重なりもない）")
again.delete()
page = (WEB / "index.html").read_text(encoding="utf-8")
for line in page.splitlines():
    if "grid-template" in line or line.startswith("<img") and "r01_c01" in line:
        print("    index.html：", line.strip())
check("grid-template-columns: 150px 100px 150px; grid-template-rows: 100px 200px; width: 400px;" in page
      and page.count("<img ") == 6 and "<script" not in page and "<table" not in page,
      "HTML は CSS のグリッドで 6 枚を並べ、表もスクリプトも使っていない")
check([l.get_name() for l in IMG.get_layers()] == ["絵"], "開いている画像は変えていない（レイヤーは「絵」1 枚のまま）")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/File/GPM"], "ファイルを書くツールなので、メニューは「ファイル」")
gu = Gimp.get_pdb().lookup_procedure("plug-in-guillotine")
print(f"    GIMP の「ガイドを使用して切り分け」（plug-in-guillotine）のメニュー：{list(gu.get_menu_paths()) if gu else 'なし'}")

print("2回目：同じフォルダに、もう一度書き出す")
before = (WEB / "index.html").read_bytes()
st, lines = run(IMG, output_folder=BASE, format="jpeg", quality=80)
print("   ", lines[0])
check(st == OK and (BASE / "banner-web (2)").is_dir() and (WEB / "index.html").read_bytes() == before,
      "前のフォルダには書かず、「banner-web (2)」を作った")
print(f"    JPEG の 1 枚目：{imageinfo.read_image_info(BASE / 'banner-web (2)' / 'images' / 'banner_r01_c01.jpg')}")
IMG.delete()

print("3回目：断る場面と、気をつける名前")
img = banner("noguide")
st, lines = run(img, output_folder=BASE)
print("    ガイドなし：", lines[0])
check(st != OK and "ガイドがありません" in lines[0] and not (BASE / "noguide-web").exists(), "ガイドがないときは断り、フォルダも作らない")
img.add_vguide(200)
lnk = BASE / "link-out"
lnk.symlink_to(BASE / "banner-web")
st, lines = run(img, output_folder=lnk)
print("    書き出す先がリンク：", lines[0])
check(st != OK and not (BASE / "banner-web" / "noguide-web").exists(), "書き出す先のフォルダがリンクのときは断った")
img.delete()
img = banner("lnkname")
img.add_vguide(200)
away = BASE / "away"
away.mkdir()
(BASE / "lnkname-web").symlink_to(away)
st, lines = run(img, output_folder=BASE)
print("    「lnkname-web」という名前のリンクが先にある：", lines[0])
check(st == OK and (BASE / "lnkname-web (2)").is_dir() and not (BASE / "lnkname-web (2)").is_symlink() and list(away.iterdir()) == [],
      "同じ名前のリンクはたどらず、「(2)」のフォルダを作った（リンク先には何も書かない）")
img.delete()
img = banner("sale#1 夏")
img.add_vguide(200)
TITLE = '</title><script>alert(1)</script>" onmouseover="alert(2)'
st, lines = run(img, output_folder=BASE, title=TITLE)
for t in lines:
    print("   ", t)
web = BASE / "sale#1 夏-web"
page = (web / "index.html").read_text(encoding="utf-8")
src = re.findall(r'<img src="([^"]+)"', page)
tl = re.findall(r"<title>(.*)</title>", page)[0]
print(f"    題名：{TITLE}")
print(f"    HTML の中の <title>：{tl}")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.title, self.aria = [], "", None
        self._in = False

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self._in = tag == "title"
        for k, v in attrs:
            if k == "aria-label":
                self.aria = (v, [a for a, _ in attrs])

    def handle_endtag(self, tag):
        self._in = False

    def handle_data(self, d):
        if self._in:
            self.title += d


tp = Tags()
tp.feed(page)
print(f"    HTML として読んだタグ：{sorted(set(tp.tags))}")
print(f"    aria-label を持つタグの属性：{tp.aria[1]}・aria-label の中身は元の題名と同じか：{'同じ' if tp.aria[0] == TITLE else 'ちがう'}")
check(set(tp.tags) <= {"html", "head", "meta", "title", "style", "body", "div", "img"} and tp.title == TITLE
      and tp.aria[0] == TITLE and "onmouseover" not in tp.aria[1],
      "「</title>」でも引用符でも、題名は題名と aria-label の中の文字のまま。script のタグも onmouseover の属性もできない")
print(f"    1 枚目の src：{src[0]}・URL として読んだ場所：{urlsplit(src[0]).path}")
check(st == OK and "<script" not in page and urlsplit(src[0]).path == src[0]
      and (web / "images" / "sale#1 夏_r01_c01.png").exists(),
      "「#」と日本語の入った画像の場所は URL の形にした（ファイルの名前はそのまま）")
img.delete()

print("失敗 1：ガイドの位置を、そのまま切る場所にした")
img = banner("dup")
for x in (0, 200, 200, 400):
    img.add_vguide(x)
xs_all, g = [], img.find_next_guide(0)
while g:
    xs_all.append(img.get_guide_position(g))
    g = img.find_next_guide(g)
naive = [0] + sorted(xs_all) + [400]
print(f"    ガイドの位置：{sorted(xs_all)}")
print(f"    そのままつないだ切る場所：{naive}・幅：{[naive[i + 1] - naive[i] for i in range(len(naive) - 1)]}")
good = slicehtml.edges(xs_all, 400)
print(f"    このツール：{good}・幅：{[good[i + 1] - good[i] for i in range(len(good) - 1)]}")
st, lines = run(img, output_folder=BASE)
print("   ", lines[-1])
check(0 in [naive[i + 1] - naive[i] for i in range(len(naive) - 1)] and good == [0, 200, 400] and st == OK,
      "そのままだと幅 0 の画像ができる。このツールは重なり・端のガイドを除いた")
img.delete()

print("失敗 2：題名を、そのまま HTML に入れた")
title = "</title><script>alert(1)</script>"
naive = f"<title>{title}</title>"
np_ = Tags()
np_.feed(naive)
print(f"    そのまま：{naive}")
print(f"    HTML として読んだタグ：{np_.tags}")
print(f"    このツール：<title>{slicehtml.html.escape(title, quote=True)}</title>")
gp = Tags()
gp.feed(slicehtml.page(title, [0, 10], [0, 10], ["a.png"], slicehtml.pieces([0, 10], [0, 10])))
check("script" in np_.tags and "script" not in gp.tags and gp.title == title,
      "そのままだと「</title>」で題名が閉じて、script のタグができる。このツールはエスケープした")

print("失敗 3：画像の名前を、そのまま src に入れた")
naive_src = "images/sale#1 夏_r01_c01.png"
print(f"    そのまま：src=\"{naive_src}\"・URL として読んだ場所：{urlsplit(naive_src).path}")
print(f"    このツール：src=\"{slicehtml.src_of('sale#1 夏_r01_c01.png')}\"")
check(urlsplit(naive_src).path == "images/sale", "そのままだと「#」から後ろが切れて、画像が見つからない")

print("記事の画像：ガイドの位置と、切った 6 枚をすき間をあけて並べたもの")
sheet = Gimp.Image.new(900, 340, Gimp.ImageBaseType.RGB)
pb = Gimp.Layer.new(sheet, "紙", 900, 340, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(pb, None, 0)
fill_rect(sheet, pb, 0, 0, 900, 340, "#eeeeee")
src_img = banner("sheet")
fl = src_img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
c = Gimp.Layer.new_from_drawable(fl, sheet)
sheet.insert_layer(c, None, 0)
c.set_offsets(10, 20)
src_img.delete()
guide_l = Gimp.Layer.new(sheet, "ガイド", 900, 340, Gimp.ImageType.RGBA_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(guide_l, None, 0)
for (x, y, w, h) in ((160, 20, 2, 300), (260, 20, 2, 300), (10, 120, 400, 2)):
    fill_rect(sheet, guide_l, x, y, w, h, "#00a8ff")
for g in got[:-1]:
    r, cc = map(int, re.findall(r"_r(\d+)_c(\d+)", g)[0])
    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, sheet, Gio.File.new_for_path(str(WEB / g)))
    sheet.insert_layer(l, None, 0)
    l.set_offsets(440 + (0, 150, 250)[cc - 1] + 12 * (cc - 1), 20 + (0, 100)[r - 1] + 12 * (r - 1))
shots = OUT / "slice_photo"
shots.mkdir(exist_ok=True)
d = sheet.duplicate()
gimp_io.export_image(d, shots / "step03-slice.png", "png")
d.delete()
check((shots / "step03-slice.png").exists(), "元の画像（ガイドを青い線で）と、このツールが切った 6 枚を並べた画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-slice.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-slice.png")
sheet.delete()
print("GPM-TEST-OK")
