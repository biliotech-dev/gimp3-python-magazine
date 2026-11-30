# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-56 写真のフォルダから Web ギャラリーを作る）。AI は使わない
# 環境設定の「メタデータを書き出す」を、5 つとも「はい」に決めてから動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, os, re, shutil, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gallery as G, gimp_io
PROC = "plug-in-gpm-gallery"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("gallery", ["step01/photo_gps.jpg", "step01/rotated.jpg", "step01/portrait.png",
                                  "step01/square.webp", "step01/alpha.png", "step01/not_image.jpg",
                                  "step01/anim.gif", "step01/bomb.png"])
EVIL = '"><img src=x onerror=alert(1)>'
shutil.copy2(src / "square.webp", src / f"{EVIL}.webp")
work = OUT / "gallery" / "work"
work.mkdir()


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    props.setdefault("input_folder", src)
    props.setdefault("output_folder", dst)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), "", [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def export_exif(img, path):
    """失敗の見本：JPEG の書き出しで、Exif を保存する設定に印を入れたまま書き出す。"""
    proc = Gimp.get_pdb().lookup_procedure("file-jpeg-export")
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    cfg.set_property("file", Gio.File.new_for_path(str(path)))
    cfg.set_property("include-exif", True)
    print(f"    設定の名前：{cfg.find_property('include-exif').get_nick()}")
    return proc.run(cfg).index(0)


def segments(path):
    """JPEG の、画素の前にある区切りの名前（APP0・APP1 など）。"""
    d, i, out = Path(path).read_bytes(), 2, []
    while i + 4 <= len(d) and d[i] == 0xFF and d[i + 1] != 0xDA:
        m = d[i + 1]
        out.append(f"APP{m - 0xE0}" if 0xE0 <= m <= 0xEF else {0xFE: "COM", 0xDB: "DQT", 0xC4: "DHT"}.get(m, f"SOF{m - 0xC0}" if 0xC0 <= m <= 0xCF else hex(m)))
        i += 2 + int.from_bytes(d[i + 2:i + 4], "big")
    return out


before = digest_dir(src)

print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "Exif・XMP・IPTC・サムネイル・コメントを、5 つとも「書き出す」に決めた")

print("失敗 1：写真の下に、ファイル名をそのまま書いた")
item = G.Item("photo-01.jpg", "thumb-01.jpg", 400, 400, Path(f"{EVIL}.webp").stem)
bad = G.naive_page("作品集", [item])
print("    " + [l for l in bad.splitlines() if l.startswith("<li>")][0])
print(f"    見つかった危ない属性：{G.risky(bad)}")
check(G.risky(bad) == ["<img onerror>"], "ファイル名の中の <img onerror=…> が、本物のタグになった")

print("失敗 2：位置情報つきの写真を、Exif を保存する設定のまま JPEG に書き出した")
img = load(src / "photo_gps.jpg")
st = export_exif(img, work / "そのまま.jpg")
img.delete()
img = load(work / "そのまま.jpg")
meta = gimp_io.metadata_summary(img)
img.delete()
print(f"    位置情報 {'あり' if meta['gps'] else 'なし'}・カメラ {'あり' if meta['camera'] else 'なし'}・日時 {'あり' if meta['datetime'] else 'なし'}")
print(f"    JPEG の中の区切り：{' '.join(segments(work / 'そのまま.jpg'))}")
check(st == OK and meta["gps"] and "APP1" in segments(work / "そのまま.jpg"), "位置情報が残った")

print("失敗 3：横向きで撮った写真（向きの情報 6）を、メタデータを消して書き出した")
img = load(src / "rotated.jpg")
gimp_io.strip_metadata(img)
gimp_io.export_image(img, work / "向き.jpg", "jpeg")
img.delete()
img = load(work / "向き.jpg")
print(f"    書き出した写真：{img.get_width()}×{img.get_height()}（撮ったときは縦長）")
check(img.get_width() > img.get_height(), "縦長の写真が、横倒しのまま残った")
side = img

print("1回目：見るだけ（番号の説明・大きい写真 1600px・小さい写真 400px）")
st, name, lines = run()
for l in lines:
    print("   ", l)
check(st == OK and name == "" and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")
check(any(l.startswith("飛ばした：not_image.jpg") for l in lines) and any(l.startswith("飛ばした：bomb.png") for l in lines),
      "画像でないファイルと、大きすぎる画像を飛ばした")

print("2回目：作って書き出す")
st, name, lines = run(mode="write")
for l in lines[:1] + lines[-3:]:
    print("   ", l)
check(any(l.startswith("環境設定で書き出す設定のもの：Exif・XMP・IPTC・サムネイル・コメント") for l in lines),
      "ツールも、環境設定が 5 つとも「書き出す」なのを読んだ")
g = dst / name
doc = (g / "index.html").read_text(encoding="utf-8")
photos = sorted(p.name for p in (g / "photos").iterdir())
print(f"    {name}：{' '.join(sorted(p.name for p in g.iterdir()))}・写真 {len(photos)} 枚（{photos[0]}〜{photos[-1]}）")
check(st == OK and name == "gallery" and len(photos) == 6 and len(list((g / "thumbs").iterdir())) == 6,
      "新しいフォルダに、大きい写真と小さい写真を 6 枚ずつ書いた")
check(any(l.startswith("飛ばした：anim.gif（アニメーション GIF") for l in lines), "アニメーション GIF は飛ばした")
print(f"    ページのタグ：{' '.join(G.tags(doc))}")
check(G.risky(doc) == [] and G.CSP in doc, "ページに script・外を指すリンクがなく、CSP の meta がある")
check(not any(s in doc for s in ("photo_gps", "rotated", "portrait", "onerror")), "元のファイル名は、ページに出していない")
metas = []
dims = {}
for p in sorted((g / "photos").iterdir()):
    im = load(p)
    metas.append(gimp_io.metadata_summary(im))
    dims[p.name] = (im.get_width(), im.get_height())
    im.delete()
print(f"    大きい写真の大きさ：{' '.join(f'{w}×{h}' for w, h in dims.values())}")
segs = sorted({s for p in (g / "photos").iterdir() for s in segments(p)} | {s for p in (g / "thumbs").iterdir() for s in segments(p)})
print(f"    JPEG の中の区切り：{' '.join(segs)}")
check(not any(m["gps"] or m["camera"] or m["datetime"] for m in metas) and not {"APP1", "APP13", "COM"} & set(segs),
      "環境設定が「書き出す」でも、12 枚とも Exif・XMP（APP1）・IPTC（APP13）・コメントがなく、位置情報・カメラ・日時もない")
check((600, 800) in dims.values(), "横向きで撮った写真は、縦長（600×800）に直した")
check((1200, 800) in dims.values(), "1600px より小さい写真は、大きくしなかった")
thumb_wh = re.findall(r'width="(\d+)" height="(\d+)"', doc)
check(all(max(int(w), int(h)) <= 400 for w, h in thumb_wh) and len(thumb_wh) == 6, "一覧の小さい写真は、長い辺 400px 以内")
first = hashlib.sha256((g / "index.html").read_bytes()).hexdigest()

print("3回目：写真の下にファイル名を書き、題にタグを入れて書き出す")
st, name3, lines3 = run(mode="write", captions="filename", title="<b>作品集</b>")
doc3 = (dst / name3 / "index.html").read_text(encoding="utf-8")
li = [l for l in doc3.splitlines() if "&lt;img" in l][0]
print(f"    {name3}：" + li[li.index("<p>"):])
print(f"    題：" + [l for l in doc3.splitlines() if l.startswith("<h1>")][0])
check(G.risky(doc3) == [] and "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;" in doc3, "ファイル名の中のタグは、ただの文字になった")
check("<h1>&lt;b&gt;作品集&lt;/b&gt;</h1>" in doc3, "題の中のタグも、ただの文字になった")
check(name3 == "gallery (2)" and hashlib.sha256((g / "index.html").read_bytes()).hexdigest() == first,
      "前のフォルダは上書きせず、別のフォルダにした")

print("4回目：断る場面")
empty = OUT / "gallery" / "empty"
empty.mkdir()
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, kw in (("入力と保存先が同じ", dict(output_folder=src)),
                  ("小さい写真のほうが大きい", dict(long_side=400, thumb_side=800)),
                  ("写真のないフォルダ", dict(input_folder=empty)),
                  ("題に見えない文字", dict(title="作品\u202e集"))):
    st, _n, l4 = run(mode="write", **kw)
    print(f"    {label}： {l4[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing and not any(empty.iterdir()),
      "4 つとも断り、何も書き出さなかった")
check(digest_dir(src) == before, "元の写真は 1 つも変えていない")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    fixed = load(g / "photos" / [k for k, v in dims.items() if v == (600, 800)][0])
    W = side.get_width() + fixed.get_width() + 60
    H = max(side.get_height(), fixed.get_height()) + 40
    sheet = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(sheet, None, "地", 0, 0, W, H, "#d9d9d9")
    for x, im in ((20, side), (side.get_width() + 40, fixed)):
        lay = Gimp.Layer.new_from_drawable(im.get_layers()[0], sheet)
        sheet.insert_layer(lay, None, 0)
        lay.set_offsets(x, 20)
    gimp_io.flatten_onto(sheet, "#d9d9d9")
    gimp_io.scale_to(sheet, W // 2, H // 2)
    gimp_io.export_image(sheet, save / "step03-gallery-rotate.png", "png")
    sheet.delete()
    fixed.delete()
if os.environ.get("GPM_KEEP_GALLERY"):         # ブラウザで見て確かめるときだけ（3回目のページ）
    shutil.copytree(dst / name3, os.environ["GPM_KEEP_GALLERY"])
side.delete()
print("GPM-TEST-OK")
