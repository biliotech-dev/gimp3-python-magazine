# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-37 シンボル）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, os, random, shutil, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io
PROC = "plug-in-gpm-symbols"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "symbols"
PARTS = BASE / "parts"
PARTS.mkdir(parents=True)


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", list(image.get_selected_layers()))
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def go(image, **props):
    """見るだけで一覧を確かめてから、同じ設定で差し替える。"""
    run(image, **props)
    return run(image, preview=False, **props)


def part(name, w, h, color, folder=PARTS, stripes=False):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "部品", 0, 0, w, h, color)
    if stripes:                                     # 縦じま（縮めかたのちがいが画素に出るように）
        for x in range(0, w, 4):
            gimp_io.add_rect_layer(img, None, "しま", x, 0, 2, h, "#1f3a5f")
        img.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    p = folder / name
    gimp_io.export_image(img, p, "png")
    img.delete()
    return p


def page(name, w=240, h=120):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    bg = gimp_io.add_rect_layer(img, None, "地", 0, 0, w, h, "#ffffff")
    img.set_file(Gio.File.new_for_path(str(BASE / name)))
    img.set_selected_layers([bg])
    return img


def link(img, path, x, y, parent=None, name=None):
    l = Gimp.LinkLayer.new(img, Gio.File.new_for_path(str(path)))
    img.insert_layer(l, parent, 0)
    l.set_offsets(x, y)
    if name:
        l.set_name(name)
    return l


def box(l):
    _, x, y = l.get_offsets()
    return (x, y, l.get_width(), l.get_height())


def file_of(l):
    return Path(l.get_file().get_path()).name


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def look(img, x, y):
    d = img.duplicate()
    d.flatten()
    v = "#" + bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8",
                                                        Gegl.AbyssPolicy.NONE)).hex()
    d.delete()
    return v


logo_a = part("logo_a.png", 40, 30, "#d03030")
logo_b = part("logo_b.png", 80, 20, "#3050d0")
logo_c = part("logo_c.png", 40, 30, "#30a050")
icon = part("icon.png", 16, 16, "#202020")
digests = {p.name: sha(p) for p in PARTS.iterdir()}

p1 = page("page1.xcf")
l1 = link(p1, logo_a, 20, 20, name="ロゴ（上）")
grp = Gimp.GroupLayer.new(p1, "フッター")
p1.insert_layer(grp, None, 0)
l2 = link(p1, logo_a, 180, 80, parent=grp, name="ロゴ（フッター）")
p2 = page("page2.xcf")
l3 = link(p2, logo_a, 100, 45, name="ロゴ")
l4 = link(p2, icon, 10, 10, name="アイコン")
p3 = page("page3.xcf")
l5 = link(p3, logo_a, 60, 60, name="ロックしたロゴ")
l5.set_lock_content(True)
l6 = link(p3, logo_a, 150, 20, name="描きこんだロゴ")
l6.rasterize()

print("1回目：部品の一覧（番号を書かずに、見るだけ）")
st, lines = run(p1)
for t in lines:
    print("    " + t)
check(st == OK and sum(1 for t in lines if t.startswith("部品 ")) == 2 and any("logo_a.png（5 か所・3 枚の画像）" in t for t in lines),
      "部品ごとに、どの画像のどのレイヤーで使っているかを出した（グループの中もふくむ）")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Image/GPM"], "ほかの画像も変えるツールなので、メニューは「画像」")

print("2回目：部品 2（logo_a.png）を logo_b.png に差し替える。まず見るだけ")
before = [box(l) for l in (l1, l2, l3, l5, l6)]
st, lines = run(p1, part="2", new_file="logo_b.png")
for t in lines:
    print("    " + t)
check(st == OK and sum(1 for t in lines if t.startswith("差し替える先：")) == 3 and [box(l) for l in (l1, l2, l3, l5, l6)] == before
      and file_of(l1) == "logo_a.png", "見るだけのときは変えない。ロックとラスタライズの 2 つは差し替える先から外した")

print("3回目：見るだけのあとで差し替える（既定の「前と同じ枠に収める」）")
st, lines = run(p1, part="2", new_file="logo_b.png", preview=False)
for t in lines:
    print("    " + t)
print(f"    リンク先：上 {file_of(l1)}・フッター {file_of(l2)}・page2 {file_of(l3)}・ロックしたもの {file_of(l5)}・描きこんだもの {file_of(l6)}")
print(f"    部品のファイルの中身：{'変わっていない' if all(sha(PARTS / n) == d for n, d in digests.items()) else '変わった'}")
check(st == OK and [file_of(l) for l in (l1, l2, l3)] == ["logo_b.png"] * 3 and box(l1) == (20, 30, 40, 10),
      "3 か所を logo_b.png に替え、前の 40×30 の枠に、縦横比のまま 40×10 で収めた（中心は同じ）")
check(file_of(l5) == "logo_a.png" and box(l5) == before[3] and l5.get_lock_content() and box(l6) == before[4]
      and all(sha(PARTS / n) == d for n, d in digests.items()), "ロックしたもの・ラスタライズしたものは変えず、部品のファイルも書きかえていない")

print("4回目：見るだけと、差し替えるときがちがう場面（いまは logo_b.png が部品 3）")
print("    " + [t for t in run(p1)[1] if t.startswith("部品 3")][0])
st, lines = run(p1, part="3", new_file="logo_c.png", preview=False)
print(f"    見るだけをせずに差し替える： {lines[0]}")
c1 = st != OK
run(p1, part="3", new_file="logo_a.png")
part("logo_a.png", 40, 30, "#000000")                    # 見るだけのあとで、新しい部品のファイルの中身を入れかえる
st, lines = run(p1, part="3", new_file="logo_a.png", preview=False)
print(f"    見るだけのあとで logo_a.png の中身を入れかえてから差し替える： {lines[0]}")
c2 = st != OK and file_of(l1) == "logo_b.png"
part("logo_a.png", 40, 30, "#d03030")
run(p1, part="3", new_file="logo_c.png")
p4 = page("page4.xcf")
l7 = link(p4, logo_b, 0, 0, name="後から置いたロゴ")
st, lines = run(p1, part="3", new_file="logo_c.png", preview=False)
print(f"    見るだけのあとで page4.xcf を開いてから差し替える： {lines[0]}")
c3 = st != OK and file_of(l7) == "logo_b.png"
check(c1 and c2 and c3, "記録がない・新しい部品の中身が変わった・一覧になかったレイヤーが増えた、の 3 つとも差し替えなかった")
p4.delete()

print("5回目：断る場面（新しい部品のファイル）")
outside = part("outside.png", 40, 30, "#ffff00", folder=BASE)
os.symlink(outside, PARTS / "link.png")
(PARTS / "fake.png").write_text("これは画像ではない")
(PARTS / "huge.png").write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 40000, 40000) + b"\x08\x06\x00\x00\x00")
(PARTS / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"/>')
cases = []
for kw, what in (({"new_file": "../outside.png"}, "「../outside.png」"), ({"new_file": str(outside)}, "フルパス"),
                 ({"new_file": "link.png"}, "フォルダの外を指すリンク link.png"), ({"new_file": "fake.png"}, "中身が文字の fake.png"),
                 ({"new_file": "huge.png"}, "頭に 40000×40000 と書いた huge.png（82 バイト）"), ({"new_file": "logo.svg"}, "SVG"),
                 ({"new_file": "none.png"}, "ないファイル"), ({"part": "9", "new_file": "logo_c.png"}, "番号 9")):
    args = dict({"part": "3"}, **kw)
    st, lines = run(p1, **args)
    print(f"    {what}： {lines[0]}")
    cases.append(st != OK)
check(all(cases) and file_of(l1) == "logo_b.png", "フォルダの外・リンク・画像でないもの・大きすぎるもの・SVG・ないファイル・番号ちがいを、8 つとも断った")

print("6回目：置きかた（中心をそろえる・左上をそろえる）")
st, lines = go(p1, part="3", new_file="logo_a.png", place="center")
print("    中心をそろえる： " + "・".join(t[len("差し替えた："):] for t in lines if t.startswith("差し替えた：") and "ロゴ（上）" in t))
c4 = st == OK and box(l1) == (20, 20, 40, 30)
st, lines = go(p1, part="2", new_file="logo_b.png", place="corner")      # logo_a.png はまた部品 2
print("    左上をそろえる： " + "・".join(t[len("差し替えた："):] for t in lines if t.startswith("差し替えた：") and "ロゴ（上）" in t))
check(c4 and st == OK and box(l1) == (20, 20, 80, 20), "中心をそろえると新しい大きさのまま中心に、左上をそろえると GIMP と同じ位置に置いた")

print("7回目：こわれた部品（終わりまで確かめ、GIMP でためしに開いてから替える）")
good = logo_a.read_bytes()
iend = good.rindex(b"IEND") - 4
idat = good.index(b"IDAT") - 4
n = struct.unpack(">I", good[idat:idat + 4])[0]
junk = bytes(n)                                    # 形はそろっているが、画素のデータが壊れた PNG
bad_idat = good[:idat + 8] + junk + struct.pack(">I", zlib.crc32(b"IDAT" + junk) & 0xFFFFFFFF) + good[idat + 12 + n:]
broken = {"text.png": "これは画像ではない".encode(), "zero.png": b"", "random.png": random.Random(1).randbytes(4096),
          "cut.png": good[:iend], "tail.png": good + b"<?php system($_GET['c']); ?>", "badidat.png": bad_idat}
before = (file_of(l1), box(l1), sha(PARTS / "logo_b.png"))
cases = []
for name, data in broken.items():
    (PARTS / name).write_bytes(data)
    st, lines = run(p1, part="3", new_file=name)
    print(f"    {name}（{len(data):,} バイト）： {lines[0]}")
    cases.append(st != OK)
check(all(cases) and (file_of(l1), box(l1), sha(PARTS / "logo_b.png")) == before,
      "文字・0 バイト・乱数・途中で切れた PNG・後ろにデータがついた PNG・画素のデータが壊れた PNG を、6 つとも断り、レイヤーは変わらなかった")
jimg = Gimp.Image.new(40, 30, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(jimg, None, "部品", 0, 0, 40, 30, "#3050d0")
gimp_io.export_image(jimg, PARTS / "plain.jpg", "jpeg", 95)
jimg.delete()
jd = (PARTS / "plain.jpg").read_bytes()
tiff = b"II*\x00" + struct.pack("<IH", 8, 1) + struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0) + struct.pack("<I", 0)
seg = b"Exif\x00\x00" + tiff
(PARTS / "turned.jpg").write_bytes(jd[:2] + b"\xff\xe1" + struct.pack(">H", len(seg) + 2) + seg + jd[2:])
st, lines = run(p1, part="3", new_file="turned.jpg")
print(f"    turned.jpg（向きの印 6 をつけた 40×30 の JPEG）： {lines[0]}")
check(st != OK and "向きの印" in lines[0] and (file_of(l1), box(l1)) == before[:2],
      "向きの印のついた JPEG は、見るだけのときに断った（リンクレイヤーは回して読み、ためしに開くときは回さないため）")

for im in (p1, p2, p3):
    im.delete()

print("8回目：差し替えのとちゅうで、部品のファイルが入れかわった（2 か所目の set_file の直前に入れかえる）")
SW = BASE / "sw"
SW.mkdir()
src = Path(os.environ["GPM_REPO"], "code/step03/gpm-symbols/gpm-symbols.py").read_text()
ns = {"__name__": "gpm_symbols_inline"}
exec(src[:src.index("\nclass Symbols(")], ns)      # ツールの中身を、このテストの中で動かす（set_file の直前に手を入れるため）


class FakeProc:
    def new_return_values(self, status, err):
        return [status, err.message if err else None]


class FakeCfg:
    def __init__(self, preview):
        self.d = {"preview": preview, "part": "1", "new_file": "new.png", "place": "fit"}

    def get_property(self, k):
        return self.d[k]


def call(img, preview):
    r = ns["swap"](FakeProc(), Gimp.RunMode.NONINTERACTIVE, img, [], FakeCfg(preview), None)
    v = r[1].get_value() if hasattr(r[1], "get_value") else r[1]
    return r[0], (v if r[0] != OK else list(v))


def layer_state(l):
    return (file_of(l), box(l), ns["layer_digest"](l)[:12])      # 画素は全部くらべる


old_png = part("old.png", 40, 30, "#d03030", folder=SW)
new_png = part("new.png", 80, 20, "#3050d0", folder=SW)
good_new, good_old = new_png.read_bytes(), old_png.read_bytes()
same_png = part("same.png", 80, 20, "#30a050", folder=SW)       # 大きさは同じで、中身がちがう
other_png = part("other.png", 70, 10, "#30a050", folder=SW)
stripe_old = part("old_stripe.png", 80, 20, "#d03030", folder=SW, stripes=True).read_bytes()
orig_set_file = Gimp.LinkLayer.set_file
results = {}
for case, what in (("same", "同じ 80×20 で中身がちがうファイル"), ("other", "70×10 のファイル"),
                   ("oldbroken", "70×10 のファイル（もとの old.png も文字に入れかえる）"),
                   ("offset", "70×10 のファイル（1 か所目は、10,20 に置いたまま縮めてある）")):
    new_png.write_bytes(good_new)
    old_png.write_bytes(stripe_old if case == "offset" else good_old)
    imgs, ls = [], []
    for i in range(3):
        im = page(f"sw{i}.xcf", 300, 200)
        l = link(im, old_png, 13 + i * 20, 21 + i * 10, name=f"ロゴ{i}")
        if i == 0 and case == "offset":                 # 使う人が、10,20 に置いたまま縮めた（縦じまの部品）
            l.set_offsets(10, 20)
            l.scale(20, 15, False)
            l.set_offsets(13, 21)
        elif i == 0:                                    # 1 か所目は、使う人が 20×15 に縮めてある
            l.set_offsets(0, 0)
            l.scale(20, 15, False)
            l.set_offsets(13, 21)
        imgs.append(im)
        ls.append(l)
    before = [layer_state(l) for l in ls]
    st, _ = call(imgs[0], True)
    count = [0]

    def hooked(self, f, case=case):
        if f.get_path() == str(new_png):
            count[0] += 1
            if count[0] == 2:
                new_png.write_bytes((same_png if case == "same" else other_png).read_bytes())
                if case == "oldbroken":
                    old_png.write_bytes("これは画像ではない".encode())
        return orig_set_file(self, f)
    Gimp.LinkLayer.set_file = hooked
    try:
        st, msg = call(imgs[0], False)
    finally:
        Gimp.LinkLayer.set_file = orig_set_file
    after = [layer_state(l) for l in ls]
    print(f"    {what}： {msg}")
    print(f"      前 {before[0][1]}・あと {after[0][1]}（1 か所目）／3 か所とも前と同じ：{after == before}")
    results[case] = (st != OK, after == before, msg, before, after)
    for im in imgs:
        im.delete()
old_png.write_bytes(good_old)
check(all(results[c][0] and results[c][1] and "もどったことを確かめました" in results[c][2] for c in ("same", "other")),
      "大きさが同じで中身がちがうときも、大きさがちがうときも止め、3 か所とも前のファイル・大きさ（20×15 もそのまま）・位置・中身にもどった")
check(results["oldbroken"][0] and not results["oldbroken"][1] and "もどしきれませんでした" in results["oldbroken"][2]
      and "もどったことを確かめました" not in results["oldbroken"][2],
      "もとの部品のファイルまで壊れたときは、「もどった」と言わずに、もどしきれなかったレイヤーを出した")
fo = results["offset"]
check(fo[0] and fo[3][0][:2] == fo[4][0][:2] and fo[3][0][2] != fo[4][0][2] and fo[3][1:] == fo[4][1:]
      and "もどしきれませんでした" in fo[2] and "置き直したあとの画素" in fo[2] and "もどったことを確かめました" not in fo[2],
      "10,20 で縮めてあったレイヤーは、ファイル・大きさ・位置はもどっても画素がちがうので、「もどしきれませんでした」と出した")

print("失敗 1：GIMP のリンクの差し替え（set_file）だけで、大きさのちがう部品に替えた")
q = page("q.xcf")
m1 = link(q, logo_a, 100, 45, name="ロゴ")
b0 = box(m1)
m1.set_file(Gio.File.new_for_path(str(logo_b)))
b1 = box(m1)
print(f"    前 {b0}（中心 {b0[0] + b0[2] / 2:.0f},{b0[1] + b0[3] / 2:.0f}）→ 後 {b1}（中心 {b1[0] + b1[2] / 2:.0f},{b1[1] + b1[3] / 2:.0f}）")
check(b1[:2] == b0[:2] and (b1[0] + b1[2] / 2, b1[1] + b1[3] / 2) != (b0[0] + b0[2] / 2, b0[1] + b0[3] / 2),
      "左上だけがそろい、ロゴの中心が右へ 20、上へ 5 ずれた")

print("失敗 2：ファイルを確かめずに、画像でないファイルへ替えた")
ok = m1.set_file(Gio.File.new_for_path(str(PARTS / "fake.png")))
print(f"    set_file の返り値 {ok}・リンク先 {file_of(m1)}・大きさ {m1.get_width()}×{m1.get_height()}")
check(file_of(m1) == "fake.png" and m1.get_width() == 80, "GIMP はエラーを出したのに、リンク先だけ fake.png に替わった（中身は前の絵のまま）")

print("失敗 3：ロックとラスタライズを見ずに替えた")
m2 = link(q, logo_a, 10, 10, name="ロックしたロゴ")
m2.set_lock_content(True)
m3 = link(q, logo_a, 60, 10, name="描きこんだロゴ")
m3.rasterize()
m2.set_file(Gio.File.new_for_path(str(logo_c)))
m3.set_file(Gio.File.new_for_path(str(logo_c)))
print(f"    ロックしたもの：リンク先 {file_of(m2)}・ロック {m2.get_lock_content()}／描きこんだもの：リンク先 {file_of(m3)}・ラスタライズ {m3.is_rasterized()}")
check(file_of(m2) == "logo_c.png" and file_of(m3) == "logo_c.png", "内容をロックしたレイヤーも、ラスタライズしたレイヤーも、リンク先が替わった")
q.delete()

print("記事の画像：左が差し替える前、右が差し替えたあと（logo_a.png → logo_b.png、前と同じ枠に収める）")
s1 = page("sample.xcf", 240, 120)
for x, y in ((20, 20), (180, 80), (100, 45)):
    link(s1, logo_a, x, y)
s1.set_selected_layers([s1.get_layers()[-1]])
sheet = Gimp.Image.new(500, 140, Gimp.ImageBaseType.RGB)
bg = Gimp.Layer.new(sheet, "地", 500, 140, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
sheet.insert_layer(bg, None, 0)
bg.fill(Gimp.FillType.FOREGROUND)


def paste(src_img, x):
    dd = src_img.duplicate()
    dd.flatten()
    l = Gimp.Layer.new_from_drawable(dd.get_layers()[0], sheet)
    sheet.insert_layer(l, None, 0)
    l.set_offsets(x, 10)
    dd.delete()


paste(s1, 10)
st, lines = go(s1, part="1", new_file="logo_b.png")
print("    " + lines[0])
paste(s1, 255)
sheet.flatten()
shots = OUT / "symbols_img"
shots.mkdir(parents=True, exist_ok=True)
gimp_io.export_image(sheet, shots / "step03-symbols.png", "png")
sheet.delete()
check(st == OK and look(s1, 40, 35) == "#3050d0" and (shots / "step03-symbols.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-symbols.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-symbols.png")
print("GPM-TEST-OK")
