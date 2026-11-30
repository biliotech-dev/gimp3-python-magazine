# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-3 CSV から差し込んで書き出す）
import hashlib, os, struct, sys, zlib
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gpm_core import gimp_io, merge
from gi.repository import GLib
PROC = "plug-in-gpm-merge"
OK = Gimp.PDBStatusType.SUCCESS
FONT = Gimp.Font.get_by_name("Noto Sans CJK JP Regular")
if FONT is None:
    skip("テストに使う日本語フォント（Noto Sans CJK JP Regular）がありません")
CSVD, DST = OUT / "csv", OUT / "written"
CSVD.mkdir(); DST.mkdir()
def png(path, w, h, rgb):
    rows = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    c = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + c(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + c(b"IDAT", zlib.compress(rows)) + c(b"IEND", b""))
def write_csv(name, text, enc="utf-8-sig"):
    p = CSVD / name
    p.write_bytes(text.encode(enc))
    return p
def run(csv, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", img)
    props = dict(dict(csv_file=csv, output_folder=DST), **props)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], 0
    return r.index(0), list(r.index(1)), r.index(2)
def text_layer(name, text, size, x, y, box=None):
    t = Gimp.TextLayer.new(img, text, FONT, size, Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_name(name)
    t.set_offsets(x, y)
    if box:
        t.resize(*box)
    return t
def names(image):
    return [l.get_name() for l in image.get_layers()]
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

img = Gimp.Image.new(800, 400, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(img, None, "背景", 0, 0, 800, 400, "#FFFFFF")
gimp_io.add_rect_layer(img, None, "{写真}", 560, 120, 200, 200, "#808080")
text_layer("{名前}", "名前", 48.0, 40, 40)
text_layer("{肩書}", "肩書", 28.0, 40, 140, box=(400, 40))
BEFORE = names(img)
png(CSVD / "wide.png", 300, 100, (200, 30, 30))
png(CSVD / "tall.png", 100, 300, (30, 30, 200))
(OUT / "secret.png").write_bytes((CSVD / "wide.png").read_bytes())
LONG = "アレクサンダー・ジョナサン・山田"
TOO_LONG = "ジョナサン・アレクサンダー・山田・ウィリアムズ・ジュニア"
CSV = write_csv("staff.csv", "名前,肩書,写真,ファイル名\n"
                "田中 太郎,デザイナー,wide.png,tanaka\n"
                "山田 花子,<span foreground=\"red\">エンジニア</span>,tall.png,yamada\n"
                "田中 太郎,営業,tall.png,tanaka\n"
                f"{LONG},営業,wide.png,long\n"
                f"{TOO_LONG},営業,wide.png,toolong\n"
                "佐藤 一郎,営業,../secret.png,sato\n")

print("1回目：試し運転（Excel の「CSV UTF-8」と同じ、BOM つきの CSV）")
st, lines, n = run(CSV)
for t in lines:
    print("   ", t)
check(st == OK and n == 0 and list(DST.iterdir()) == [], "差し込む場所と列を確かめ、一覧だけ出した")

print("2回目：書き出す（ファイル名は「ファイル名」の列）")
st, lines, n = run(CSV, name_column="ファイル名", dry_run=False)
for t in lines[3:]:
    print("   ", t)
made = sorted(p.name for p in DST.iterdir())
print("    書き出したファイル：", made)
check(st == OK and n == 4, "6 行のうち 4 行を書き出した")
check("tanaka (2).png" in made, "同じ名前の 2 行目は「 (2)」。前のファイルは上書きしない")
check(any("long.png（文字を小さくした 1 か所）" in t for t in lines), "長い名前は、文字を小さくして枠に収めた")
check(any("5 行目" in t and "収まりません" in t for t in lines), "6 割まで小さくしても収まらない行は、書き出さずに×")
check(any("6 行目" in t and "外を指しています" in t for t in lines), "CSV のフォルダの外の画像は読まない")
y = load(DST / "yamada.png")
lay = y.get_layers()[0]
px = lambda x, yy: [round(v, 2) for v in lay.get_pixel(x, yy).get_rgba()[:3]]
print("    yamada.png の写真の枠（左の端・真ん中）：", px(565, 220), px(660, 220))
check(px(565, 220) == [1.0, 1.0, 1.0] and px(660, 220)[2] > 0.3 > px(660, 220)[0],
      "縦長の写真は、枠（200×200）の高さに合わせ、真ん中に置いた（灰色の枠は消えた）")
y.delete()
check(names(img) == BEFORE, "開いている画像は変えていない")

print("3回目（失敗1）：CSV を UTF-8 として、そのまま読む")
header, _rows = merge.read_table_naive(CSV.read_bytes())
print("    1 行目の列の名前：", header)
missing, _ = merge.match_fields(header, ["名前", "肩書", "写真"])
print("    見つからない差し込みの名前：", missing)
check(missing == ["名前"], "先頭の BOM がついたままで、「名前」の列が見つからない")
header, _rows = merge.read_table(merge.decode_csv(CSV.read_bytes())[0])
check(header[0] == "名前", "このツールは BOM を外して読む")

print("4回目（失敗2）：長い名前を、そのまま文字レイヤーに入れる")
d = img.duplicate()
t = [l for l in d.get_layers() if l.get_name() == "{名前}"][0]
t.set_text(TOO_LONG)
_ok, x, _y = t.get_offsets()
print(f"    {{名前}}（枠を決めていない文字レイヤー）：左 {x}px、幅 {t.get_width()}px、右の端 {x + t.get_width()}px（画像の幅 800px）")
check(x + t.get_width() > 800, "文字レイヤーが広がり、画像の右の端から出た")
t2 = [l for l in d.get_layers() if l.get_name() == "{肩書}"][0]
t2.set_text("グラフィックデザイナー兼ウェブディレクター")
w = Gimp.text_get_extents_font("グラフィックデザイナー兼ウェブディレクター", 28.0, FONT)[1]
print(f"    {{肩書}}（枠 400×40 の文字レイヤー）：レイヤーの幅 {t2.get_width()}px、文字の幅 {w}px")
check(t2.get_width() == 400 and w > 400, "枠を決めた文字レイヤーは、はみ出した分を黙って切る（折り返した 2 行目は見えない）")
d.delete()

print("5回目（失敗3）：「ファイル名」の列を、そのままファイル名にする")
NAIVE = OUT / "naive"
NAIVE.mkdir()
_h, rows = merge.read_table(merge.decode_csv(CSV.read_bytes())[0])
for row in [rows[0], rows[2]]:
    d = img.duplicate()
    [l for l in d.get_layers() if l.get_name() == "{肩書}"][0].set_text(row["肩書"])
    f = gimp_io.visible_copy(d, "png")
    gimp_io.export_image(f, merge.output_naive(NAIVE, row, "ファイル名"), "png")
    f.delete(); d.delete()
print("    2 行を書き出したあとのフォルダ：", sorted(p.name for p in NAIVE.iterdir()))
check(len(list(NAIVE.iterdir())) == 1, "同じ「tanaka」の 2 行目が、1 行目のファイルを上書きした")
print("    「../x」の行なら：", merge.output_naive(NAIVE, {"f": "../x"}, "f").relative_to(OUT))
print("    このツールの名前：", merge.output_stem({"f": "../x"}, "f", 7))

print("6回目：信用できない CSV と、使えないテンプレート")
bad = [
    ("Shift_JIS の CSV", write_csv("sjis.csv", "名前,肩書,写真\n鈴木,営業,wide.png\n", "cp932"), True),
    ("行が 501 行", write_csv("many.csv", "名前,肩書,写真\n" + "a,b,wide.png\n" * 501), False),
    ("向きを変える見えない文字", write_csv("rlo.csv", "名前,肩書,写真\n\u202egnp.exe,b,wide.png\n"), False),
    ("同じ名前の列", write_csv("dup.csv", "名前,名前,肩書,写真\na,b,c,wide.png\n"), False),
    ("画像に絶対パス", write_csv("abs.csv", "名前,肩書,写真\na,b,/etc/passwd\n"), None),
    ("大きすぎる CSV", write_csv("big.csv", "名前,肩書,写真\n" + ("a" * 400 + ",b,wide.png\n") * 3000), False),
]
os.symlink(CSVD / "wide.png", CSVD / "link.png")
bad.append(("画像のリンク", write_csv("link.csv", "名前,肩書,写真\na,b,link.png\n"), None))
for what, path, ok in bad:
    st, lines, n = run(path, dry_run=ok is not None)
    msg = lines[0] if ok is not False else lines[0]
    if ok is None:
        msg = [t for t in lines if "×" in t][0].strip()
    print(f"    {what}：", msg[:80])
    if ok is True:
        check(st == OK and "Shift_JIS" in lines[0], f"{what}も読める")
    elif ok is None:
        check(st == OK and n == 0, f"{what}は、その行を書き出さない")
    else:
        check(st != OK, f"{what}は断った")
t = [l for l in img.get_layers() if l.get_name() == "{名前}"][0]
t.set_markup("<b>名</b>前")
st, lines, n = run(CSV)
print("    飾りのある文字レイヤー：", lines[0][:60])
check(st != OK, "一部に飾りのある文字レイヤーは、飾りが消えるので断った")
print("    飾りのある文字レイヤーの get_text()：", t.get_text())
t.set_text("名前")
probe = text_layer("probe", "x", 20.0, 0, 0)
probe.set_text('<span foreground="red">エンジニア</span>')
check(probe.get_markup() is None and probe.get_text().startswith("<span"), "CSV の文字は、マークアップとして読まない（そのままの文字）")
img.remove_layer(probe)
check(names(img) == BEFORE, "最後まで、開いている画像のレイヤーは同じ")
print("GPM-TEST-OK")
