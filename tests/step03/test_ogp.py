# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-58 記事の一覧から OGP 画像）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import os, struct, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, ogp as O
PROC = "plug-in-gpm-ogp"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("ogp")
FMT = "R'G'B'A u8"
LONG = "GIMP 3.2 で、写真の空だけを明るくする。マスクを使わない、いちばん短い手順"
CSV = ("title,slug,date\n"
       f"{LONG},sky-brighten,2026-11-01\n"
       "はじめてのレイヤー,first-layer,2026-11-03\n"
       "保存先の外に出る名前,../../outside,2026-11-05\n"
       "見えない文字\u202eの題,hidden-char,2026-11-06\n"
       "同じ slug の 2 本目,first-layer,2026-11-07\n")
(src / "posts.csv").write_bytes(CSV.encode("utf-8-sig"))            # Excel の「CSV UTF-8」と同じ、BOM つき
md = src / "md"
md.mkdir()
(md / "autumn-photo.md").write_text('---\ntitle: "秋の写真：紅葉を、白く飛ばさずに撮る"\ndate: 2026-11-02\n---\n本文\n', encoding="utf-8")
(md / "yaml-trick.md").write_text("---\ntitle: !!python/object/apply:os.system ['id']\nslug: yaml-trick\n---\n", encoding="utf-8")
(md / "no-head.md").write_text("# 見出しだけ\n", encoding="utf-8")
(md / ".draft.md").write_text("---\ntitle: 下書き\n---\n", encoding="utf-8")
os.symlink(src / "posts.csv", md / "link.md")


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    props.setdefault("output_folder", dst)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), 0, [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


def show(lines):
    for l in lines:
        print("    " + l)


def chunks(path):
    raw, kinds, i = Path(path).read_bytes(), [], 8
    while i < len(raw):
        n, t = struct.unpack(">I4s", raw[i:i + 8])
        kinds.append(t.decode())
        i += 12 + n
    return sorted(set(kinds))


def white_right(path):
    """右の余白（x＝1121〜1199）の、タイトルの行の高さに、白に近い画素がいくつあるか。"""
    im = load(path)
    x0 = O.W - O.MARGIN + 1
    px = bytes(im.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x0, O.TITLE_BOX[1], O.W - x0, O.TITLE_BOX[3]),
                                                   1.0, FMT, Gegl.AbyssPolicy.NONE))
    size = (im.get_width(), im.get_height())
    im.delete()
    return size, sum(1 for i in range(0, len(px), 4) if min(px[i:i + 3]) > 200)


before = digest_dir(src)
font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")

print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()) and font is not None, "メタデータを 5 つとも「書き出す」に決め、書体 Noto Sans CJK JP Bold がある")

print("失敗 1：長いタイトルを、折り返さずに 1 行で置いた")
img = Gimp.Image.new(O.W, O.H, Gimp.ImageBaseType.RGB)
t = Gimp.TextLayer.new(img, LONG, font, 72.0, Gimp.Unit.pixel())
img.insert_layer(t, None, 0)
t.set_offsets(O.MARGIN, 200)
print(f"    72px・1 行：文字のレイヤーの幅 {t.get_width()}px・右のはし x＝{O.MARGIN + t.get_width()}（画像の幅は {O.W}px）")
check(O.MARGIN + t.get_width() > O.W, "タイトルが画像の右から、はみ出した")
img.delete()

print("失敗 2：Excel で保存した CSV（BOM つき）を、utf-8 で読んだ")
head = O.naive_header((src / "posts.csv").read_bytes())
print(f"    1 行目の名前：{', '.join(ascii(h) for h in head)}")
print(f"    「title」の列：{'ある' if 'title' in head else 'ない'}")
check("title" not in head and head[0] == "\ufefftitle", "先頭の見えない BOM がくっついて、title の列が見つからない")

print("失敗 3：slug を、そのままファイル名にした")
p = O.naive_path(dst, "../../outside")
inside = p.resolve().is_relative_to(dst.resolve())
print(f"    out/../../outside.png → {p.resolve().relative_to(OUT)}（OUT の直下）・保存先のフォルダの中：{'はい' if inside else 'いいえ'}")
check(not inside, "保存先のフォルダの外を指した（書きこんではいない）")

print("1回目：見るだけ（CSV）")
st, n, lines = run(list_file=src / "posts.csv")
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")
check(sum(l.startswith("飛ばした：") for l in lines) == 3, "外に出る slug・見えない文字・同じ slug の 3 件を飛ばした")

print("2回目：作って書き出す（CSV）")
st, n, lines = run(list_file=src / "posts.csv", site_name="塾のブログ", mode="write")
show([l for l in lines if l.startswith("→")])
names = sorted(x.name for x in dst.iterdir())
check(st == OK and n == 2 and names == ["first-layer.png", "sky-brighten.png"], "2 枚を slug の名前で書いた")
check(not (OUT / "outside.png").exists() and not (dst.parent / "outside.png").exists(), "保存先のフォルダの外には、何も書かなかった")
for name in names:
    size, white = white_right(dst / name)
    print(f"    {name}：{size[0]}×{size[1]}・右の余白の白い画素 {white}・{(dst / name).stat().st_size:,} バイト")
    check(size == (O.W, O.H) and white == 0, f"{name} は 1200×630 で、文字が右の余白に入っていない")
kinds = chunks(dst / "sky-brighten.png")
print(f"    PNG の中の種類：{' '.join(kinds)}")
check(not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"}, "環境設定が「書き出す」でも、PNG に Exif・XMP・文字の情報は入っていない")
check(digest_dir(src) == before, "元の CSV は変えていない")

print("3回目：Markdown のフォルダ（見るだけ）")
st, n, lines = run(md_folder=md)
show(lines)
check(st == OK and any(l.startswith("autumn-photo.png") for l in lines), "slug のない記事は、ファイル名（autumn-photo）を使った")
check(any("!!python/object/apply:os.system" in l.replace(" ／ ", "") for l in lines if l.startswith("yaml-trick.png")), "YAML のタグは動かさず、ただの文字のタイトルにした")
check(not any("link" in l or "draft" in l for l in lines), "リンクと「.」で始まるファイルは読まなかった")

print("4回目：同じ CSV で、もう 1 回書き出す")
st, n, lines = run(list_file=src / "posts.csv", mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "first-layer (2).png").exists() and len(list(dst.iterdir())) == 4, "上書きせず、別の名前にした")

print("5回目：断る場面")
listing = sorted(x.name for x in dst.iterdir())
(src / "sjis.csv").write_bytes("title,slug\n件名,a\n".encode("cp932"))
(src / "noslug.csv").write_bytes("title,url\n件名,a\n".encode("utf-8"))
(src / "long.csv").write_bytes(f"title,slug\n{'とても' * 39}長い,long\n".encode("utf-8"))
res = []
for label, props in (("CSV とフォルダの両方", {"list_file": src / "posts.csv", "md_folder": md}),
                     ("どちらも選ばない", {}),
                     ("Shift_JIS の CSV", {"list_file": src / "sjis.csv"}),
                     ("slug の列がない", {"list_file": src / "noslug.csv"}),
                     ("119 文字のタイトル", {"list_file": src / "long.csv"})):
    st, n, lines = run(mode="write", **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(x.name for x in dst.iterdir()) == listing, "5 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    p = load(dst / "sky-brighten.png")
    gimp_io.export_image(p, save / "step03-ogp.png", "png")
    p.delete()
print("GPM-TEST-OK")
