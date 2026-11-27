# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-18 srcset・picture の HTML）
import os, shutil, sys, urllib.parse
from html.parser import HTMLParser
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, srcset

PROC = "plug-in-gpm-srcset"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
FIX = FIXTURES / "step02" / "srcset"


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
    return r.index(0), [list(r.index(i)) for i in range(1, 5)], None


class Tags(HTMLParser):
    """HTML を、ブラウザと同じように属性に分けて読む（確かめるため）。"""
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def attrs_of(html_text, tag):
    return [a for t, a in Tags(html_text).tags if t == tag]


def urls(srcset_text):
    return [(urllib.parse.unquote(u), d) for u, d in srcset.parse_srcset(srcset_text)]


def show(lines):
    for t in lines:
        print("   ", t)


def fresh(name):
    d = OUT / name
    d.mkdir()
    return d


def opened(path):
    img, _ = gimp_io.open_checked(path)
    return img


photo = opened(FIX / "photo.png")
before = (photo.get_width(), photo.get_height(), len(photo.get_layers()))

print("1回目：最初の値のまま（WebP と JPEG・幅 480,800,1200,1600,2400・sizes 100vw）")
out1 = fresh("src1")
st, (lines, notes, saved, html_lines), err = run(photo, output_folder=out1, alt="夕方の空と湖")
show(lines)
print("    書き出したもの：", saved)
check(st == OK and len(saved) == 11 and saved[-1] == "photo-srcset.html", "画像 10 枚と HTML ができた")
check(len(notes) == 1 and "2400px は作りません" in notes[0], "元より大きい 2400px は作らないと知らせた")
for name, w, h in (("photo-480w.jpg", 480, 300), ("photo-2000w.jpg", 2000, 1250), ("photo-800w.webp", 800, 500)):
    im = opened(out1 / name)
    print(f"    {name}：{im.get_width()}x{im.get_height()}")
    check((im.get_width(), im.get_height()) == (w, h), f"{name} は {w}x{h}")
    im.delete()
print("    HTML：")
show(html_lines)
text = (out1 / "photo-srcset.html").read_text(encoding="utf-8")
img = attrs_of(text, "img")[0]
source = attrs_of(text, "source")[0]
check((img["width"], img["height"], img["alt"]) == ("2000", "1250", "夕方の空と湖") and "loading" not in img,
      "img に width・height・alt が入った。loading=\"lazy\" は最初はつけない")
check(source["type"] == "image/webp" and urls(source["srcset"])[0] == ("photo-480w.webp", ["480w"]), "source は WebP")
check(urls(img["srcset"]) == [(f"photo-{w}w.jpg", [f"{w}w"]) for w in (480, 800, 1200, 1600, 2000)],
      "srcset を読み直すと、5 つの JPEG と幅が正しく並ぶ")
im = opened(out1 / "photo-1200w.jpg")
md = gimp_io.metadata_summary(im)
print("    書き出した JPEG のメタデータ（あるもの）：", [k for k, v in md.items() if v])
check(gimp_io.metadata_summary(photo)["gps"] and not md["gps"] and not md["camera"], "元にある位置情報は、書き出した JPEG にない")
im.delete()
check((out1 / "photo-800w.webp").read_bytes()[8:12] == b"WEBP", "WebP の中身は WebP")

print("2回目（失敗1）：ファイル名に空白と「,」がある")
named = fresh("src2_in") / "summer sale, 2026.png"
shutil.copy2(FIX / "photo.png", named)
summer = opened(named)
naive = ", ".join(f"summer sale, 2026-{w}w.jpg {w}w" for w in (480, 800))
print("    名前をそのまま並べた srcset：", naive)
print("    読み直すと：", srcset.parse_srcset(naive))
check(srcset.parse_srcset(naive)[0] == ("summer", ["sale"]), "そのままだと、場所が「summer」で切れる")
out2 = fresh("src2")
st, (lines, notes, saved, html_lines), err = run(summer, output_folder=out2, format="jpeg", widths="480,800",
                                                 alt="夏のセール")
show(html_lines)
img = attrs_of("\n".join(html_lines), "img")[0]
print("    読み直すと：", srcset.parse_srcset(img["srcset"]))
check(urls(img["srcset"]) == [("summer sale, 2026-480w.jpg", ["480w"]), ("summer sale, 2026-800w.jpg", ["800w"])]
      and all((out2 / n).is_file() for n in saved), "%20・%2C の形にすると、元の名前のファイルを正しく指す")

print("3回目（失敗2）：alt に「\"」と「<」がある")
alt = '写真展「光」の"作品" <1>'
naive = f'<img src="a.jpg" alt="{alt}">'
print("    そのまま入れた alt を読み直すと：", attrs_of(naive, "img")[0].get("alt"))
check(attrs_of(naive, "img")[0].get("alt") != alt, "そのままだと、alt が途中で切れる")
st, (lines, notes, saved, html_lines), err = run(photo, output_folder=fresh("src3"), format="jpeg", widths="480",
                                                 alt=alt)
show(html_lines)
print("    読み直すと：", attrs_of("\n".join(html_lines), "img")[0]["alt"])
check(attrs_of("\n".join(html_lines), "img")[0]["alt"] == alt, "html.escape すると、alt が元のまま読める")

print("4回目（失敗3）：小さな写真（900x600）で 1600px まで作ろうとする")
small = opened(FIX / "small.png")
up = fresh("src4_up")
for w, h in ((900, 600), (1600, 1067)):
    d = small.duplicate()
    gimp_io.scale_to(d, w, h)
    gimp_io.export_image(d, up / f"small-{w}.jpg", "jpeg", 82)
    d.delete()
print("    そのまま 900px：", (up / "small-900.jpg").stat().st_size, "バイト／1600px に広げたもの：",
      (up / "small-1600.jpg").stat().st_size, "バイト")
check((up / "small-1600.jpg").stat().st_size > (up / "small-900.jpg").stat().st_size, "広げると、中身は増えないのにファイルは重くなる")
st, (lines, notes, saved, html_lines), err = run(small, output_folder=fresh("src4"), format="jpeg",
                                                 widths="480,800,1200,1600", alt="湖")
show(lines[:1] + notes)
check(st == OK and saved == ["small-480w.jpg", "small-800w.jpg", "small-900w.jpg", "small-srcset.html"],
      "1200・1600 は作らず、元の 900px を入れた")

print("5回目：alt を空に・lazy をつける・置き場所を /images/ に")
st, (lines, notes, saved, html_lines), err = run(photo, output_folder=fresh("src5"), format="webp", widths="800",
                                                 lazy=True, prefix="/images/")
show(notes)
show(html_lines)
img = attrs_of("\n".join(html_lines), "img")[0]
check(st == OK and img.get("loading") == "lazy" and img["alt"] == "" and img["src"] == "/images/photo-800w.webp"
      and len(notes) == 1 and "alt が空" in notes[0], "lazy あり・alt は空（知らせる）・置き場所つき")

print("6回目：同じフォルダにもう一度（上書きしない）")
d1 = digest_dir(out1)
st, (lines, notes, saved, html_lines), err = run(photo, output_folder=out1, alt="夕方の空と湖")
print("    書き出したもの（はじめの 2 つと HTML）：", saved[:2], saved[-1])
check(st == OK and saved[0] == "photo-2-480w.webp" and saved[-1] == "photo-2-srcset.html"
      and all(digest_dir(out1)[k] == v for k, v in d1.items()), "全部に「-2」をつけた。前のは変わっていない")
out6 = fresh("src6")
(out6 / "photo-1200w.jpg").write_text("ほかのファイル")
st, (lines, notes, saved, html_lines), err = run(photo, output_folder=out6, format="jpeg", alt="x")
print("    photo-1200w.jpg だけがあるとき：", saved[:2])
check(saved[0] == "photo-2-480w.jpg" and (out6 / "photo-1200w.jpg").read_text() == "ほかのファイル",
      "1 つでも同じ名前があれば、組ごと「-2」にした")

print("7回目：断るもの")
n_images = len(Gimp.get_images())
out7 = fresh("src7")
for props, why in (({}, "フォルダを選んでいない"),
                   ({"output_folder": out7, "widths": "abc"}, "数字でない幅"),
                   ({"output_folder": out7, "widths": ",".join(str(100 + i) for i in range(11))}, "幅が 11 個"),
                   ({"output_folder": out7, "widths": "480,9000"}, "9000px の幅"),
                   ({"output_folder": out7, "sizes": '100vw" onerror="alert(1)'}, "「\"」の入った sizes"),
                   ({"output_folder": out7, "sizes": "100vw; x"}, "「;」の入った sizes"),
                   ({"output_folder": out7, "alt": "1行目\n2行目"}, "改行の入った alt"),
                   ({"output_folder": out7, "prefix": "javascript:alert(1)/"}, "javascript: の置き場所")):
    st, r, err = run(photo, **props)
    check(st == ERR, f"{why}は断った（{err}）")
link = OUT / "src_link"
link.symlink_to(out7)
st, r, err = run(photo, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")
check(list(out7.iterdir()) == [], "断ったときは、何も書いていない")
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check((photo.get_width(), photo.get_height(), len(photo.get_layers())) == before, "元の画像は変わっていない")
if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    keep = Path(os.environ["GPM_SAVE_IMAGES"])
    d = photo.duplicate()
    gimp_io.scale_to(d, 600, 375)
    gimp_io.flatten_onto(d)
    gimp_io.export_image(d, keep / "step02-srcset-photo.png", "png")
    d.delete()
    sheet = Gimp.Image.new(820, 267, Gimp.ImageBaseType.RGB)    # 左：900px を 1600px に広げたもの、右：2000px から縮めた 1600px
    gimp_io.add_rect_layer(sheet, None, "台紙", 0, 0, 820, 267, "#FFFFFF")
    for k, path in enumerate((up / "small-1600.jpg", out1 / "photo-1600w.jpg")):
        im = opened(path)
        w, h = im.get_width(), im.get_height()
        edge = h // 3 + min(w, h) // 8                            # 白い丸の下のふち（見本の絵の作り方から）
        im.crop(150, 100, w // 2 - 75, edge - 50)
        Gimp.context_push()
        Gimp.context_set_interpolation(Gimp.InterpolationType.NONE)   # 画素を見せるため、ぼかさずに 8/3 倍
        im.scale(400, 267)
        Gimp.context_pop()
        layer = Gimp.Layer.new_from_drawable(im.get_layers()[0], sheet)
        sheet.insert_layer(layer, None, 0)
        layer.set_offsets(k * 420, 0)
        im.delete()
    sheet.flatten()
    gimp_io.export_image(sheet, keep / "step02-srcset-upscale.png", "png")
    sheet.delete()
print("GPM-TEST-OK")
