# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-64 納品の仕様チェック）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import csv, hashlib, io, json, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import delivery as D, gimp_io
PROC = "plug-in-gpm-delivery"
OK = Gimp.PDBStatusType.SUCCESS
A98 = Path("/usr/share/color/icc/ghostscript/a98.icc")
src, dst = fresh_dirs("delivery")
imgs = src / "納品"
imgs.mkdir()
if not A98.is_file():
    skip("Adobe RGB 互換のプロファイル（ghostscript の a98.icc）がありません")
SPEC = {"name": "商品画像 2026冬", "pattern": "item_###_{main|sub1|sub2}.{jpg|png}", "count": [8, 20],
        "formats": ["jpeg", "png"], "width": 1200, "height": 1200, "color": ["rgb"], "profile": "sRGB",
        "alpha": False, "max_kb": 2000}
NAIVE = r"item_\d{3}_(main|sub\d)\.(jpg|png)"


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    props.setdefault("image_folder", imgs)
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


def digest(folder):
    return hashlib.sha256(b"".join(p.name.encode() + (b"L" if p.is_symlink() else p.read_bytes())
                                   for p in sorted(folder.iterdir()))).hexdigest()[:12]


def make(name, fmt, w=1200, h=1200, gray=False, alpha=False, profile=None):
    im = Gimp.Image.new(w, h, Gimp.ImageBaseType.GRAY if gray else Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(im, None, "地", 0, 0, w, h, "#E8E0D0")
    gimp_io.add_rect_layer(im, None, "商品", w // 4, h // 4, w // 2, h // 2, "#3A6EA5")
    im.flatten()
    if alpha:
        im.get_layers()[0].add_alpha()
    if profile:
        im.set_color_profile(Gimp.ColorProfile.new_from_file(Gio.File.new_for_path(str(profile))))
    gimp_io.export_image(im, imgs / name, fmt)
    im.delete()


def line_of(lines, name):
    return next(l for l in lines if l[2:].startswith(name))


print("0回目：環境設定と、テストの納品フォルダ（画像はすべて GIMP で作って書き出す）")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
make("item_001_main.jpg", "jpeg")
make("item_001_sub1.jpg", "jpeg")
make("item_002_main.jpg", "jpeg", 1000, 1000)
make("item_003_main.jpg", "png")                       # 中身は PNG（名前だけ .jpg）
make("item_004_main.png", "png", profile=A98)          # Adobe RGB 互換のプロファイルを埋めこむ
make("item_005_main.png", "png", alpha=True)
make("item_００６_main.jpg", "jpeg")                    # 数字が全角
make("item_007_main.jpg", "jpeg", gray=True)
make("item_008_main.png.jpg", "jpeg")                  # 拡張子が 2 つ
make("=1+2.jpg", "jpeg")
(imgs / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
(imgs / "item_009_main.jpg").symlink_to(src / "外.jpg")
(src / "外.jpg").write_bytes((imgs / "item_001_main.jpg").read_bytes())
(src / "spec.json").write_text(json.dumps(SPEC, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"    {'・'.join(sorted(p.name for p in imgs.iterdir()))}")
before = digest(imgs)
check(all(prefs.values()) and len(list(imgs.iterdir())) == 12, "メタデータを 5 つとも「書き出す」に決め、ファイル 12 個（隠しファイルとリンクを含む）を用意した")

print("失敗 1：拡張子で形式を決めた")
head = (imgs / "item_003_main.jpg").read_bytes()[:8]
print(f"    item_003_main.jpg：拡張子では {D.naive_format('item_003_main.jpg')}・頭の 8 バイト {head.hex(' ')} では {D.sniff(head)}")
check(D.naive_format("item_003_main.jpg") == "jpeg" and D.sniff(head) == "png", "名前は .jpg でも、中身は PNG だった")

print("失敗 2：色の種類（RGB）だけを見て、プロファイルを見なかった")
i4 = D.read_info(imgs / "item_004_main.png")
i1 = D.read_info(imgs / "item_001_main.jpg")
print(f"    item_004_main.png：色 {i4.color}・プロファイル「{i4.profile}」")
print(f"    item_001_main.jpg：色 {i1.color}・プロファイル「{i1.profile}」")
check(i4.color == "rgb" and "A98" in (i4.profile or ""), "RGB なので通しそうになったが、中は Adobe RGB 互換のプロファイルだった")

print("失敗 3：仕様書の正規表現を、そのまま re.match で使った")
reg = D.pattern_regex(SPEC["pattern"])
for n in ("item_００６_main.jpg", "item_008_main.png.jpg"):
    print(f"    {n}：re.match {D.naive_name_ok(n, NAIVE)}・決まりの形 {reg.fullmatch(n) is not None}")
check(D.naive_name_ok("item_００６_main.jpg", NAIVE) and D.naive_name_ok("item_008_main.png.jpg", NAIVE),
      "全角の数字も、拡張子が 2 つの名前も、決まりに合うと言ってしまった")

print("1回目：見るだけ")
st, n, lines = run(spec_file=src / "spec.json", output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "何も書き出さなかった")
check(lines[0] == "仕様書「商品画像 2026冬」：ファイル 10 個・目安を満たす 2 個・× 8 個"
      and not any(".DS_Store" in l or "item_009" in l for l in lines),
      "隠しファイルとリンクは見ず、10 個のうち 2 個が目安を満たした")
check("拡張子と中身がちがう（中身は png）" in line_of(lines, "item_003_main.jpg")
      and "Artifex Software A98" in line_of(lines, "item_004_main.png") and "透明がある" in line_of(lines, "item_005_main.png")
      and "名前が決まり" in line_of(lines, "item_００６_main.jpg") and "名前が決まり" in line_of(lines, "item_008_main.png.jpg")
      and "色の種類が gray" in line_of(lines, "item_007_main.jpg") and "幅 1000" in line_of(lines, "item_002_main.jpg"),
      "中身の形式・プロファイル・透明・全角の数字・2 つの拡張子・グレー・幅を、それぞれ × にした")

print("2回目：報告の CSV を書き出す")
st, n, lines = run(spec_file=src / "spec.json", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
rep = dst / D.REPORT
raw = rep.read_bytes()
txt = raw.decode("utf-8-sig")
for l in txt.splitlines()[:4]:
    print("    " + l)
check(st == OK and n == 1 and raw.startswith(b"\xef\xbb\xbf") and "\r\n'=1+2.jpg," in txt and "\r\n=1+2.jpg" not in txt,
      "BOM つきの UTF-8 で書き、「=1+2.jpg」の頭に ' をつけた")
check(digest(imgs) == before, "納品のフォルダは何も変わっていない（名前・中身とも）")

print("3回目：プロファイルを入れない決まりの仕様書")
spec2 = dict(SPEC, name="PNG だけ・プロファイルなし", pattern="item_###_main.png", formats=["png"], profile=None, count=[1, 3])
spec2.pop("alpha")
(src / "spec2.json").write_text(json.dumps(spec2, ensure_ascii=False), encoding="utf-8")
st, n, lines = run(spec_file=src / "spec2.json", output_folder=dst)
show([lines[0]] + [l for l in lines if l[2:].startswith(("item_004", "item_005", "item_001_main"))])
check(st == OK and "入れない決まり" in line_of(lines, "item_004_main.png") and "× ファイルの数が 10 個（1〜3 個）" in lines,
      "Adobe RGB 互換のプロファイルが入っていると言い、ファイルの数が多いことも出した")

print("4回目：もう 1 回書き出す")
h0 = hashlib.sha256(raw).hexdigest()
st, n, lines = run(spec_file=src / "spec.json", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "delivery-check (2).csv").exists() and hashlib.sha256(rep.read_bytes()).hexdigest() == h0,
      "上書きせず、別の名前にした（前の報告は変わっていない）")

print("5回目：断る場面")
bad = {"知らない項目": dict(SPEC, size=1200), "正規表現の決まり": dict(SPEC, pattern=r"item_\d{3}_.*"),
       "時間のかかる正規表現": dict(SPEC, pattern="(a+)+$")}
for k, v in bad.items():
    (src / f"{k}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
(src / "dup.json").write_text('{"pattern": "item_###.jpg", "formats": ["jpeg"], "formats": ["png"]}', encoding="utf-8")
(src / "sjis.json").write_bytes(json.dumps(SPEC, ensure_ascii=False).encode("cp932"))
(src / "big.json").write_text(json.dumps(dict(SPEC, name="x" * 70000)), encoding="utf-8")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in [(f"{k}（{v['pattern'] if 'pattern' in k or '正規' in k else 'size'}）", {"spec_file": src / f"{k}.json"}) for k, v in bad.items()] + [
        ("同じ項目を 2 回", {"spec_file": src / "dup.json"}), ("70KB の仕様書", {"spec_file": src / "big.json"}),
        ("報告を納品のフォルダに書く", {"spec_file": src / "spec.json", "output_folder": imgs, "mode": "write"}),
        ("Shift_JIS の仕様書", {"spec_file": src / "sjis.json"})]:
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(res) == 7 and sorted(p.name for p in dst.iterdir()) == listing and digest(imgs) == before,
      "7 つとも断り、何も書き出さず、納品のフォルダも変えなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（報告の CSV を表にした画像）
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    rows = list(csv.reader(io.StringIO(txt, newline="")))
    out = Gimp.Image.new(1200, 760, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 760, "#FFFFFF")
    title = Gimp.TextLayer.new(out, "納品の仕様チェック（delivery-check.csv）", font, 34.0, Gimp.Unit.pixel())
    out.insert_layer(title, None, 0)
    title.set_color(Gegl.Color.new("#222222"))
    title.set_offsets(36, 22)
    for y, r in enumerate(rows):
        top = 96 + y * 58
        if y % 2 == 0:
            gimp_io.add_rect_layer(out, None, "帯", 20, top - 10, 1160, 58, "#F2EFEA")
        cells = (r[0], r[1], r[2], f"{r[3]}×{r[4]}" if y else "大きさ", r[5], r[10] if y else r[10])
        for x, v in zip((36, 330, 380, 450, 590, 660), cells):
            v = v.replace("・", " / ") if x == 660 else v
            size = next((z for z in (22, 18, 15, 13) if Gimp.text_get_extents_font(v or " ", float(z), font)[1] <= 1170 - x), 13)
            if Gimp.text_get_extents_font(v or " ", float(size), font)[1] > 1170 - x:
                v = v[:34] + "…"
            t = Gimp.TextLayer.new(out, v or " ", font, float(size), Gimp.Unit.pixel())
            out.insert_layer(t, None, 0)
            t.set_color(Gegl.Color.new(("#C53D43" if r[1] == "×" else "#2E7D32") if y and x == 330 else "#333333"))
            t.set_offsets(x, top)
    out.flatten()
    gimp_io.export_image(out, save / "step03-delivery.png", "png")
    out.delete()
print("GPM-TEST-OK")
