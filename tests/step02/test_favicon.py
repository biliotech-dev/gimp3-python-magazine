# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-17 ファビコン・アプリアイコン一式）
import hashlib, json, os, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import favicon, gimp_io

PROC = "plug-in-gpm-favicon"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "favicon_png"
PNG.mkdir()
FIX = FIXTURES / "step02" / "favicon"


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
    return r.index(0), [r.index(i) for i in range(1, 5)], None


def px(img, x, y):
    l = img.get_layers()[0]
    return tuple(l.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))


def digest(img):
    l = img.get_layers()[0]
    return hashlib.sha256(bytes(l.get_buffer().get(Gegl.Rectangle.new(0, 0, l.get_width(), l.get_height()), 1.0,
                                                   "R'G'B'A u8", Gegl.AbyssPolicy.NONE))).hexdigest()


def keep(img, name):
    """記事の画像（見本をそのまま PNG に）。"""
    d = img.duplicate()
    d.flatten()
    gimp_io.export_image(d, PNG / name, "png")
    d.delete()


def show(lines):
    for t in lines:
        print("   ", t)


def fresh(name):
    d = OUT / name
    d.mkdir()
    return d


def opened(name):
    img, _ = gimp_io.open_checked(FIX / name)
    return img


bold = opened("bold.png")
before = (digest(bold), bold.get_width(), bold.get_height(), len(bold.get_layers()))
keep(bold, "step02-favicon-bold.png")

print("1回目：最初の値のまま（切り抜き・ico は 16 と 32・マスカブルは丸いロゴ用）")
out1 = fresh("fav1")
st, (sheet, lines, notes, saved), err = run(bold, output_folder=out1)
show(lines)
print("    作ったもの：", list(saved))
check(st == OK and list(saved) == ["favicon", "favicon.ico", "apple-touch-icon.png", "icon-192.png", "icon-512.png",
                                   "icon-maskable-512.png", "manifest.webmanifest", "favicon-tags.html"],
      "フォルダ favicon の中に 7 個できた")
check(list(notes) == [], "知らせはない")
f = out1 / "favicon"
print("    favicon.ico の中の大きさ：", sorted(favicon.ico_sizes((f / "favicon.ico").read_bytes())))
check(sorted(favicon.ico_sizes((f / "favicon.ico").read_bytes())) == [(16, 16), (32, 32)], "ico には 32 と 16 が入っている")
ico = load(f / "favicon.ico")
print("    GIMP で開き直した ico のレイヤー：", sorted((l.get_width(), l.get_height()) for l in ico.get_layers()))
check(sorted((l.get_width(), l.get_height()) for l in ico.get_layers()) == [(16, 16), (32, 32)], "GIMP でも 2 枚として開ける")
ico.delete()
for name, size, corner in (("apple-touch-icon.png", 180, (255, 255, 255, 255)), ("icon-192.png", 192, (0, 0, 0, 0)),
                           ("icon-512.png", 512, (0, 0, 0, 0)), ("icon-maskable-512.png", 512, (255, 255, 255, 255))):
    im, _ = gimp_io.open_checked(f / name)
    c = px(im, 0, 0) if im.get_layers()[0].has_alpha() else px(im, 0, 0)[:3] + (255,)
    print(f"    {name}：{im.get_width()}x{im.get_height()}・左上の画素 {c}・透明あり {im.get_layers()[0].has_alpha()}")
    check((im.get_width(), im.get_height()) == (size, size) and (c[3] == 0 if corner[3] == 0 else c == corner),
          f"{name} は {size}px。左上は {'透明' if corner[3] == 0 else '白で塗った'}")
    im.delete()
m = json.loads((f / "manifest.webmanifest").read_text(encoding="utf-8"))
print("    manifest の icons：", [(i["src"], i["sizes"], i.get("purpose", "")) for i in m["icons"]])
check(m["name"] == "My Site" and len(m["icons"]) == 3 and m["icons"][2]["purpose"] == "maskable", "manifest は 3 つのアイコン")
print("    favicon-tags.html：")
show((f / "favicon-tags.html").read_text(encoding="utf-8").splitlines())
check((sheet.get_width(), sheet.get_height()) == (760, 460), "見本の画像は 760x460")
keep(sheet, "step02-favicon-sheet-bold.png")
sheet.delete()

print("2回目（失敗1）：細い線だけのロゴ")
thin = opened("thin.png")
st, (sheet, lines, notes, saved), err = run(thin, output_folder=fresh("fav2"))
show(notes)
check(st == OK and len(notes) == 1 and "明るいタブ" in notes[0] and "暗いタブ" in notes[0], "16px で見えにくいと知らせた（明るい・暗いの両方）")
keep(sheet, "step02-favicon-sheet-thin.png")
sheet.delete()

print("3回目（失敗2）：黒いロゴを透明のまま")
black = opened("black.png")
st, (sheet, lines, notes, saved), err = run(black, output_folder=fresh("fav3"))
show(notes)
check(st == OK and len(notes) == 1 and "暗いタブ" in notes[0] and "明るいタブ" not in notes[0], "暗いタブでだけ見えにくいと知らせた")
keep(sheet, "step02-favicon-sheet-black.png")
sheet.delete()

print("4回目（失敗3）：四角いロゴを、丸いロゴ用（直径 80%）のマスカブルに")
badge = opened("badge.png")
st, (sheet, lines, notes, saved), err = run(badge, output_folder=fresh("fav4"))
show(notes)
check(st == OK and len(notes) == 1 and "欠けます" in notes[0], "安全な円の外にはみ出すと知らせた")
keep(sheet, "step02-favicon-sheet-badge.png")
sheet.delete()
st, (sheet, lines, notes, saved), err = run(badge, output_folder=fresh("fav4b"), maskable="square")
show(lines[:1])
check(st == OK and list(notes) == [], "収め方を square にすると、はみ出さない")
keep(sheet, "step02-favicon-sheet-badge-square.png")
sheet.delete()

print("5回目：横長の写真（切り抜き と、余白・マスカブルなし）")
banner = opened("banner.png")
check(gimp_io.metadata_summary(banner)["gps"], "元の画像には位置情報がある")
out5 = fresh("fav5")
st, (sheet, lines, notes, saved), err = run(banner, output_folder=out5)
show(notes)
check(st == OK and len(notes) == 2 and "左右を 350px ずつ" in notes[0] and "欠けます" in notes[1],
      "左右を 350px ずつ切ったと知らせた。写真は円の外にもあると知らせた")
sheet.delete()
im, _ = gimp_io.open_checked(out5 / "favicon" / "icon-512.png")
md = gimp_io.metadata_summary(im)
print("    書き出した PNG のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check(not md["gps"] and not md["camera"], "位置情報は入っていない")
im.delete()
st, (sheet, lines, notes, saved), err = run(banner, output_folder=fresh("fav5b"), fit="pad", maskable="none")
show(lines[:1])
check(st == OK and list(notes) == [] and "maskable" not in (OUT / "fav5b" / "favicon" / "manifest.webmanifest").read_text(),
      "余白を足すと、切れない。マスカブルを作らないと、manifest にも書かない")
sheet.delete()

print("6回目：小さなロゴ（200x200）")
small = opened("small.png")
st, (sheet, lines, notes, saved), err = run(small, output_folder=fresh("fav6"))
show(notes)
check(st == OK and len(notes) == 1 and "引き延ばし" in notes[0], "引き延ばしになると知らせた")
sheet.delete()

print("7回目：同じフォルダにもう一度（上書きしない）")
d1 = digest_dir(out1 / "favicon")
st, (sheet, lines, notes, saved), err = run(bold, output_folder=out1, name='A&B "<x>"', prefix="/assets/")
sheet.delete()
print("    作ったフォルダ：", saved[0], "／中身：", len(saved) - 1, "個")
check(st == OK and saved[0] == "favicon (2)" and digest_dir(out1 / "favicon") == d1, "「favicon (2)」に書いた。前のは変わっていない")
m = json.loads((out1 / "favicon (2)" / "manifest.webmanifest").read_text(encoding="utf-8"))
t = (out1 / "favicon (2)" / "favicon-tags.html").read_text(encoding="utf-8")
print("    manifest の name：", m["name"], "／tags の 1 行目：", t.splitlines()[0])
check(m["name"] == 'A&B "<x>"' and m["icons"][0]["src"] == "/assets/icon-192.png" and "<x>" not in t,
      "名前は json の中で元のまま。HTML には名前を入れない")

print("8回目：断るもの")
tiny = opened("tiny.png")
n_images = len(Gimp.get_images())
out8 = fresh("fav8")
(out8 / "favicon").write_text("ふつうのファイル")
for props, why in (({}, "フォルダを選んでいない"),
                   ({"output_folder": out8, "background": "white"}, "色の名前"),
                   ({"output_folder": out8, "name": "My\nSite"}, "名前に改行"),
                   ({"output_folder": out8, "name": "x" * 46}, "名前が 46 文字"),
                   ({"output_folder": out8, "prefix": "//evil.example/"}, "ほかのサイトを指す置き場所"),
                   ({"output_folder": out8, "prefix": "javascript:alert(1)/"}, "javascript: の置き場所"),
                   ({"output_folder": out8, "prefix": "/a/../b/"}, "「..」の置き場所")):
    st, r, err = run(bold, **props)
    check(st == ERR, f"{why}は断った（{err}）")
st, r, err = run(tiny, output_folder=out8)
check(st == ERR, f"40x40 の画像は断った（{err}）")
link = OUT / "fav_link"
link.symlink_to(out8)
st, r, err = run(bold, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")
check(sorted(x.name for x in out8.iterdir()) == ["favicon"] and (out8 / "favicon").is_file(), "断ったときは、何も作っていない")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
st, (sheet, lines, notes, saved), err = run(bold, output_folder=out8)
sheet.delete()
check(st == OK and saved[0] == "favicon (2)", "同じ名前のファイルがあれば「favicon (2)」にした")
check((digest(bold), bold.get_width(), bold.get_height(), len(bold.get_layers())) == before, "元の画像は変わっていない")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    for p in PNG.glob("*.png"):
        shutil.copy2(p, Path(os.environ["GPM_SAVE_IMAGES"]) / p.name)
print("GPM-TEST-OK")
