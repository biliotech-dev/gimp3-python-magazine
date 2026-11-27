# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-46 メタデータの一括編集）
import hashlib, os, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
import gi
from gi.repository import GLib
gi.require_version("GExiv2", "0.10")
from gi.repository import GExiv2
from gpm_core import gimp_io, location, metaedit as M
from gpm_core.metatags import has_gps

PROC = "plug-in-gpm-metatag"
OK = Gimp.PDBStatusType.SUCCESS
JP = "Noto Sans CJK JP Regular"
src, dst = fresh_dirs("metatag")
base = src.parent


def gfile(p):
    return Gio.File.new_for_path(str(p))


def photo(path, sky, sun):
    img = Gimp.Image.new(320, 200, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "空", 0, 0, 320, 200, sky)
    gimp_io.add_rect_layer(img, None, "川", 0, 140, 320, 60, "#2d4a6b")
    gimp_io.add_rect_layer(img, None, "日", 200, 60, 50, 50, sun)
    img.flatten()
    gimp_io.export_image(img, path, "jpeg", 85)
    img.delete()


def irb(rid, data):
    pad = b"\x00" if len(data) % 2 else b""
    return b"8BIM" + rid.to_bytes(2, "big") + b"\x00\x00" + len(data).to_bytes(4, "big") + data + pad


def iim(rec, ds, v):
    return bytes([0x1C, rec, ds]) + len(v).to_bytes(2, "big") + v


def put_app13(path, *blocks):
    seg = M.PS_HEADER + b"".join(blocks)
    raw = path.read_bytes()
    path.write_bytes(raw[:2] + b"\xff\xed" + (len(seg) + 2).to_bytes(2, "big") + seg + raw[2:])


def add_digest(path):
    """IPTC（0x0404）の入っている APP13 に、Photoshop の IPTC の印（0x0425 ＝ IPTC の MD5）を足す。"""
    raw = path.read_bytes()
    for m, s, n in M._segments(raw):
        body = raw[s:s + n]
        if m == 0xED and body.startswith(M.PS_HEADER):
            blocks = M.irb_blocks(body[len(M.PS_HEADER):])
            iptc = [b[3] for b in blocks if b[0] == 0x0404]
            if iptc:
                seg = body + M.irb_block(0x0425, hashlib.md5(iptc[0]).digest())
                path.write_bytes(raw[:s - 4] + b"\xff\xed" + (len(seg) + 2).to_bytes(2, "big") + seg + raw[s + n:])
                return


def digest_line(name, data):
    stored, cur = M.iptc_digest(data)
    print(f"    {name}：0x0425 の印 {stored.hex()[:8] if stored else None}・いまの IPTC の MD5 {cur.hex()[:8] if cur else None}・"
          f"合っている {stored == cur}")
    return stored is not None and stored == cur


photo(src / "a.jpg", "#e0884a", "#ffe08a")
photo(src / "b.jpg", "#7aa7d6", "#ffffff")
photo(src / "l.jpg", "#9a7ad6", "#ffffff")
put_app13(src / "a.jpg", irb(0x040C, b"OLD-PREVIEW-JPEG"))             # Photoshop の見本の画像（中身は見本の印）
put_app13(src / "l.jpg", irb(0x0404, iim(2, 25, b"caf\xe9") + iim(2, 90, b"M\xfcnchen")))   # UTF-8 の印のない古い IPTC
md = Gimp.Metadata.load_from_file(gfile(src / "a.jpg"))
md.set_tag_string("Exif.GPSInfo.GPSLatitudeRef", "N")
md.set_tag_string("Exif.GPSInfo.GPSLatitude", "35/1 40/1 0/1")
md.set_tag_string("Exif.GPSInfo.GPSLongitudeRef", "E")
md.set_tag_string("Exif.GPSInfo.GPSLongitude", "139/1 45/1 0/1")
md.set_tag_multiple("Xmp.dc.subject", ["猫"])
md.set_tag_multiple("Iptc.Application2.Keywords", ["猫"])
md.set_tag_string("Iptc.Application2.City", "Tokyo")
md.set_tag_string("Exif.Image.Artist", "Old Exif Author")
md.set_tag_string("Exif.Image.ImageDescription", "old exif desc")
md.set_tag_multiple("Iptc.Application2.Byline", ["Old IPTC Author"])
md.set_tag_string("Exif.Image.XPKeywords", " ".join(str(b) for b in "oldxp1;oldxp2".encode("utf-16-le") + b"\0\0"))
md.set_tag_string("Exif.Image.XPAuthor", " ".join(str(b) for b in "Old XP".encode("utf-16-le") + b"\0\0"))
md.set_tag_multiple("Xmp.lr.hierarchicalSubject", ["animal|cat"])
md.set_xmp_tag_struct("Xmp.xmp.Thumbnails", GExiv2.StructureType.SEQ)
md.set_tag_string("Xmp.xmp.Thumbnails[1]/xmpGImg:image", "T0xELVRIVU1C")
md.set_tag_string("Xmp.xmp.Thumbnails[1]/xmpGImg:format", "JPEG")
md.save_to_file(gfile(src / "a.jpg"))
add_digest(src / "a.jpg")
print("見本の写真 a.jpg：", sorted(md.get_exif_tags()) + sorted(md.get_xmp_tags()) + sorted(md.get_iptc_tags()))
print("Photoshop の区切り：", sorted(hex(i) for i in M.irb_ids((src / "a.jpg").read_bytes())))
img = Gimp.Image.new(64, 64, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "c", 0, 0, 64, 64, "#888888")
gimp_io.export_image(img, src / "c.png", "png")
img.delete()
os.symlink(src / "a.jpg", src / "link.jpg")
before = digest_dir(src)
A = (src / "a.jpg").read_bytes()


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), gfile(v) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        return r.index(0), 0, [r.index(1).message if isinstance(r.index(1), GLib.Error) else str(r.index(1))]
    return OK, r.index(1), list(r.index(2) or [])


def tags(p):
    m = Gimp.Metadata.load_from_file(gfile(p))
    return m, list(m.get_exif_tags()), list(m.get_xmp_tags()), list(m.get_iptc_tags())


def show(lines):
    for line in lines:
        print("   ", line)


fail = base / "fail"
fail.mkdir()
print("失敗 1：GIMP で開いて、JPEG で書き出しなおした")
img = load(src / "a.jpg")
gimp_io.export_image(img, fail / "a.jpg", "jpeg", 85)
img.delete()
F1 = (fail / "a.jpg").read_bytes()
m1, e1, x1, i1 = tags(fail / "a.jpg")
same1 = M.image_part(F1) == M.image_part(A)
print(f"    画素のデータ：元と同じ {same1}・大きさ {len(A)} → {len(F1)} バイト・キーワード {len(m1.get_tag_multiple('Xmp.dc.subject') or [])} 個")
check(not same1 and not x1 and not i1, "書き出すと画素を圧縮しなおすので、画素のデータが変わり、元のキーワードも消えた")

print("失敗 2：キーワードのない b.jpg のコピーに、「,」でつないだ 1 つの文字として書いた")
(fail / "b.jpg").write_bytes((src / "b.jpg").read_bytes())
m2 = Gimp.Metadata.load_from_file(gfile(fail / "b.jpg"))
m2.set_tag_string("Xmp.dc.subject", "猫, 夕焼け, 東京")
m2.save_to_file(gfile(fail / "b.jpg"))
kw2 = tags(fail / "b.jpg")[0].get_tag_multiple("Xmp.dc.subject")
print(f"    読み返したキーワード：{list(kw2)}（{len(kw2)} 個）")
check(list(kw2) == ["猫, 夕焼け, 東京"], "3 つのつもりが、「猫, 夕焼け, 東京」という長い 1 つのキーワードになった")

print("失敗 3：コピーにキーワードだけ足した")
(fail / "c.jpg").write_bytes(A)
m3 = Gimp.Metadata.load_from_file(gfile(fail / "c.jpg"))
m3.set_tag_multiple("Xmp.dc.subject", ["猫", "夕焼け", "東京"])
m3.save_to_file(gfile(fail / "c.jpg"))
_, e3, x3, _ = tags(fail / "c.jpg")
found3 = location.find_in_bytes((fail / "c.jpg").read_bytes())
print(f"    位置情報：{has_gps(e3, x3)}（見つかった場所 {sorted(found3)}）")
check(has_gps(e3, x3) and "exif" in found3, "キーワードは入ったが、撮った場所の緯度・経度もそのまま残った")

print("1回目：見るだけ（最初の値）")
kw = "夕焼け、東京, 猫"
common = dict(input_folder=src, output_folder=dst, creator="山田花子", rights="(c) 2026 Hanako Yamada",
              description="夕方の川べり", keywords=kw)
st, n, plan = run(**common)
show(plan)
check(st == OK and n == 0 and list(dst.iterdir()) == [], "成功し、保存先には何も書いていない")
check("IPTC に UTF-8 の印はないが、UTF-8 として読めた（Keywords）" in plan[0],
      "見本の写真の IPTC（GExiv2 が印なしで書いた UTF-8）は、UTF-8 として読んだ")
check(plan[0].startswith("a.jpg：キーワード 1 → 3 個（足す：夕焼け・東京）、作者・著作権・説明を書く、"
                         "位置情報：あり → 消す、地名の欄（市・国など）は残ります"), "a.jpg の予定：足すキーワードと、位置情報を消すこと")
check("消す項目：Windows の作者（XPAuthor）・Exif の作者・Exif の説明・XMP の見本の画像・Photoshop の見本の画像" in plan[0],
      "日本語の作者・説明は Exif に入らないので前の Exif の値を消す、と見本の画像を消す、を知らせた")
check("残る項目：Windows のキーワード（XPKeywords）・Lightroom の階層のキーワード（lr:hierarchicalSubject）" in plan[0],
      "「足す」では、Windows と Lightroom のキーワードは残る、と知らせた")
check(plan[1].startswith("b.jpg：キーワード 0 → 3 個") and "位置情報" not in plan[1], "b.jpg には位置情報がない")
check(plan[2] == "l.jpg：キーワード 1 → 4 個（足す：夕焼け・東京・猫）、作者・著作権・説明を書く、地名の欄（市・国など）は残ります、"
                 "IPTC に UTF-8 の印がなく、UTF-8 として読めない値を Latin-1 として読み、UTF-8 で書き直す（Keywords・City）",
      "印のない古い IPTC の「café」を 1 個と数え、Latin-1 として読んで書き直すと知らせた")
check(any(p == "c.png：JPEG ではないので飛ばしました" for p in plan)
      and any(p.startswith("link.jpg：リンクなので飛ばしました") for p in plan), "PNG とリンクは理由つきで飛ばした")

print("2回目：別のフォルダに書き出す")
st, n, plan = run(mode="write", **common)
names = sorted(p.name for p in dst.iterdir())
print("    保存先：", names)
check(st == OK and n == 3 and names == ["a.jpg", "b.jpg", "l.jpg"], "3 つのコピーを書いた")
check(digest_dir(src) == before, "入力のフォルダは、名前も中身も変わっていない")
OUTA = (dst / "a.jpg").read_bytes()
check(all(M.image_part((dst / f).read_bytes()) == M.image_part((src / f).read_bytes()) for f in names),
      "画素のデータ（SOS から最後まで）は、元と 1 バイトもちがわない")
m, e, x, i = tags(dst / "a.jpg")
print(f"    XMP のキーワード {list(m.get_tag_multiple('Xmp.dc.subject'))}・IPTC のキーワード {list(m.get_tag_multiple('Iptc.Application2.Keywords'))}")
check(list(m.get_tag_multiple("Xmp.dc.subject")) == ["猫", "夕焼け", "東京"]
      and list(m.get_tag_multiple("Iptc.Application2.Keywords")) == ["猫", "夕焼け", "東京"],
      "キーワードは XMP にも IPTC にも、1 語ずつ 3 つ入った（元の「猫」が先頭）")
print(f"    作者 XMP {list(m.get_tag_multiple('Xmp.dc.creator'))}・IPTC {list(m.get_tag_multiple('Iptc.Application2.Byline'))}・Exif の作者の欄 {'Exif.Image.Artist' in e}・XPAuthor {'Exif.Image.XPAuthor' in e}")
check(list(m.get_tag_multiple("Xmp.dc.creator")) == ["山田花子"] and list(m.get_tag_multiple("Iptc.Application2.Byline")) == ["山田花子"]
      and "Exif.Image.Artist" not in e and "Exif.Image.XPAuthor" not in e,
      "作者は XMP も IPTC も「山田花子」だけ。前の「Old IPTC Author」「Old Exif Author」「Old XP」は残っていない")
print(f"    著作権 Exif「{m.get_tag_string('Exif.Image.Copyright')}」・説明 IPTC「{m.get_tag_string('Iptc.Application2.Caption')}」・Exif の説明の欄 {'Exif.Image.ImageDescription' in e}")
check(m.get_tag_string("Exif.Image.Copyright") == "(c) 2026 Hanako Yamada" and "Exif.Image.ImageDescription" not in e
      and m.get_tag_string("Iptc.Application2.Caption") == "夕方の川べり",
      "英数字の著作権は Exif にも書き、日本語の説明は Exif の前の値を消して XMP と IPTC にだけ書いた")
check(m.get_tag_string("Iptc.Envelope.CharacterSet") == "\x1b%G", "IPTC に「UTF-8 で書いた」という印（ESC % G）を入れた")
found = location.find_in_bytes(OUTA)
thumbs = [t for t in x if t.startswith("Xmp.xmp.Thumbnails")]
print(f"    位置情報：{has_gps(e, x)}（見つかった場所 {sorted(found)}）・XMP の見本の画像 {thumbs}・Photoshop の区切り {sorted(hex(v) for v in M.irb_ids(OUTA))}")
check(not has_gps(e, x) and not ({"exif", "xmp"} & found), "Exif の GPS は消えた（バイト列を探しても見つからない）")
check(not thumbs and b"OLD-PREVIEW-JPEG" not in OUTA, "XMP の見本の画像と、Photoshop の見本の画像（0x40c）も消えた")
digest_line("元の a.jpg", A)
check(digest_line("書き出した a.jpg", OUTA) and M.iptc_digest(OUTA)[0] != M.iptc_digest(A)[0],
      "IPTC が変わったので、0x0425 の印を新しい IPTC の MD5 に書き直した")
check(m.get_tag_string("Iptc.Application2.City") == "Tokyo", "市の欄は残る（予定の一覧で知らせたとおり）")
check("Exif.Image.XPKeywords" in e and "Xmp.lr.hierarchicalSubject" in x, "「足す」なので、Windows と Lightroom のキーワードは残った（一覧のとおり）")
ml = tags(dst / "l.jpg")[0]
lst = M.read_iptc((dst / "l.jpg").read_bytes())
print(f"    l.jpg：IPTC のキーワード {list(ml.get_tag_multiple('Iptc.Application2.Keywords'))}・市 {ml.get_tag_string('Iptc.Application2.City')}・UTF-8 の印 {lst.utf8}")
check(list(ml.get_tag_multiple("Iptc.Application2.Keywords")) == ["café", "夕焼け", "東京", "猫"]
      and ml.get_tag_string("Iptc.Application2.City") == "München" and lst.utf8 and not lst.legacy,
      "印のない古い IPTC の「café」は消えずに残り、市の「München」も UTF-8 で書き直して読める")
i2 = load(dst / "a.jpg")
check(i2.get_width() == 320 and i2.get_height() == 200, "書いたコピーは GIMP で開ける（320×200）")
i2.delete()

print("3回目：もう一度、キーワードを「海」に入れかえて書き出す")
st, n, plan = run(mode="write", keyword_mode="replace", input_folder=src, output_folder=dst, keywords="海")
print("    " + plan[0])
names = sorted(p.name for p in dst.iterdir())
print("    保存先：", names)
check(st == OK and "a (2).jpg" in names and "a.jpg" in names, "前のコピーは上書きせず、「a (2).jpg」の名前で作った")
m4, e4, x4, _ = tags(dst / "a (2).jpg")
check(list(m4.get_tag_multiple("Xmp.dc.subject")) == ["海"] and list(m4.get_tag_multiple("Iptc.Application2.Keywords")) == ["海"],
      "入れかえると、キーワードは「海」だけになった")
check(not {"Exif.Image.XPKeywords", "Exif.Image.XPAuthor"} & set(e4) and "Xmp.lr.hierarchicalSubject" not in x4
      and "消す項目：Windows の作者（XPAuthor）・Windows のキーワード（XPKeywords）・Lightroom の階層のキーワード（lr:hierarchicalSubject）" in plan[0],
      "入れかえると、Windows と Lightroom のキーワードも消え、一覧にも「消す項目」と出た")
st, n, plan = run(keyword_mode="clear", input_folder=src, output_folder=dst)
print("    " + plan[0])
check(st == OK and plan[0].startswith("a.jpg：キーワード 1 → 0 個（全部消す）"), "「キーワードを全部消す」を選ぶと、見るだけの一覧に「全部消す」と出た")

print("4回目：保存先に、外のファイルを指すリンク a.jpg を置いておく")
dst4 = base / "out4"
dst4.mkdir()
victim = base / "victim.txt"
victim.write_text("DO NOT OVERWRITE")
os.symlink(victim, dst4 / "a.jpg")
st, n, plan = run(mode="write", input_folder=src, output_folder=dst4, keywords="海")
names = sorted(p.name for p in dst4.iterdir())
print("    保存先：", names, "・victim.txt：", victim.read_text())
check(st == OK and names == ["a (2).jpg", "a.jpg", "b.jpg", "l.jpg"] and (dst4 / "a.jpg").is_symlink()
      and victim.read_text() == "DO NOT OVERWRITE", "リンクの名前には書かず（O_EXCL で作れない）、「a (2).jpg」で作った。リンクの先は変わっていない")

print("5回目：断る場面")
inner = src / "out"
inner.mkdir()
broken = base / "broken"
broken.mkdir()
(broken / "x.jpg").write_bytes(b"\xff\xd8\xff\xe1\x00\x10Exif\x00\x00" + b"\x00" * 30)
dst2 = base / "out2"
dst2.mkdir()
res = []
for what, kw4 in (("同じフォルダ", dict(input_folder=src, output_folder=src, keywords="海")),
                  ("入力の中の保存先", dict(input_folder=src, output_folder=inner, keywords="海")),
                  ("22 文字のキーワード", dict(input_folder=src, output_folder=dst2, keywords="あ" * 22)),
                  ("見えない文字の作者", dict(input_folder=src, output_folder=dst2, creator="Hanako\u202e")),
                  ("書くものがない", dict(input_folder=src, output_folder=dst2, location="keep")),
                  ("空で入れかえる", dict(input_folder=src, output_folder=dst2, keyword_mode="replace", creator="x")),
                  ("壊れた JPEG", dict(input_folder=broken, output_folder=dst2, keywords="海", mode="write"))):
    st, n, msg = run(**kw4)
    print(f"    {what}： {msg[0]}")
    res.append(st != OK)
inner.rmdir()
check(all(res) and list(dst2.iterdir()) == [] and digest_dir(src) == before,
      "7 つとも断り、保存先に何も残さず、入力も変えなかった")

print("6回目：UTF-8 の印と 0x0425 の印のある d.jpg（別のフォルダ）")
srcd, dstd = base / "in_d", base / "out_d"
srcd.mkdir()
dstd.mkdir()
photo(srcd / "d.jpg", "#c07040", "#ffe08a")
md = Gimp.Metadata.load_from_file(gfile(srcd / "d.jpg"))
md.set_tag_multiple("Iptc.Application2.Keywords", ["oldkw"])
md.set_tag_multiple("Iptc.Application2.Byline", ["Old Byline"])
md.set_tag_string("Iptc.Envelope.CharacterSet", "\x1b%G")
md.save_to_file(gfile(srcd / "d.jpg"))
add_digest(srcd / "d.jpg")
D = (srcd / "d.jpg").read_bytes()
st, n, plan = run(input_folder=srcd, output_folder=dstd, creator="山田花子", keywords="夕焼け", mode="write")
show(plan)
OUTD = (dstd / "d.jpg").read_bytes()
digest_line("元の d.jpg", D)
check(st == OK and digest_line("書き出した d.jpg", OUTD) and M.iptc_digest(OUTD)[0] != M.iptc_digest(D)[0]
      and M.read_iptc(OUTD).values.get("Iptc.Application2.Byline") == ["山田花子"],
      "d.jpg でも、0x0425 の印を新しい IPTC に合わせ、一覧にもそう出した")

print("記事の画像：写真と、書き出したコピーのメタデータ")
img = load(src / "a.jpg")
img.resize(720, 260, 20, 30)
for layer in img.get_layers():
    layer.resize_to_image_size()
gimp_io.flatten_onto(img, "#ffffff")
lines = ["書き出したコピー（a.jpg）",
         "キーワード：" + "・".join(m.get_tag_multiple("Xmp.dc.subject")),
         "作者：" + "・".join(m.get_tag_multiple("Iptc.Application2.Byline")),
         "説明：" + m.get_tag_string("Iptc.Application2.Caption"),
         "位置情報・見本の画像：" + ("あり" if has_gps(e, x) else "消した"),
         "画素のデータ：" + ("元と同じ" if M.image_part(OUTA) == M.image_part(A) else "変わった")]
t = Gimp.TextLayer.new(img, "\n".join(lines), Gimp.Font.get_by_name(JP), 20, Gimp.Unit.pixel())
img.insert_layer(t, None, 0)
t.set_offsets(360, 40)
img.flatten()
shots = OUT / "metatag_img"
shots.mkdir()
gimp_io.export_image(img, shots / "step03-metatag.png", "png")
img.delete()
check((shots / "step03-metatag.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    shutil.copy2(shots / "step03-metatag.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-metatag.png")
print("GPM-TEST-OK")
