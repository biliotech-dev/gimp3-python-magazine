# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-62 Excel の台帳と画像の突き合わせ）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import csv, hashlib, io, os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests", "fixtures"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, ledger as L
from make_ledger_fixtures import IMAGES, LEDGER, bomb_bytes, xlsx_bytes
PROC = "plug-in-gpm-ledger"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("ledger")
imgs = src / "images"
imgs.mkdir()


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
    return hashlib.sha256(b"".join(p.name.encode() + p.read_bytes() for p in sorted(folder.iterdir()))).hexdigest()[:12]


print("0回目：環境設定と、テストの台帳・画像")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
for name in IMAGES:                                   # 画像は GIMP で作って書き出す（EF-300 だけ小さい）
    w, h = (400, 300) if name.startswith("EF") else (1000, 1000)
    im = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(im, None, "地", 0, 0, w, h, "#E8E0D0")
    gimp_io.export_image(im, imgs / name, "jpeg" if name.endswith(".jpg") else "png")
    im.delete()
(src / "台帳.xlsx").write_bytes(xlsx_bytes(LEDGER))
buf = io.StringIO(newline="")
csv.writer(buf).writerows(LEDGER)
(src / "台帳.csv").write_bytes(("\ufeff" + buf.getvalue()).encode("utf-8"))
(src / "doctype.xlsx").write_bytes(xlsx_bytes(LEDGER, doctype=True))
(src / "bomb.xlsx").write_bytes(bomb_bytes())
(src / "utf16.xlsx").write_bytes(xlsx_bytes(LEDGER, doctype=True, encoding="utf-16"))
(src / "fake.xlsx").write_bytes(b"this is not a zip")
print(f"    台帳 {len(LEDGER) - 1} 行・画像 {len(IMAGES)} 枚：{'・'.join(sorted(p.name for p in imgs.iterdir()))}")
before = digest(imgs)
check(all(prefs.values()) and len(list(imgs.iterdir())) == 8, "メタデータを 5 つとも「書き出す」に決め、画像 8 枚を用意した")

print("失敗 1：数値のセルを、そのまま文字にした")
naive = L.read_xlsx(xlsx_bytes(LEDGER), naive_numbers=True)
right = L.read_xlsx(xlsx_bytes(LEDGER))
print(f"    5 行目の商品コード：{naive[4][0].text}（正しくは {right[4][0].text}）・4 行目：{naive[3][0].text}（正しくは {right[3][0].text}）")
codes, _ = L.codes_from(naive, "商品コード", key=L.naive_key)
res1 = L.match(codes, IMAGES, key=L.naive_key, suffix=False)
check("4567.0" in [c.shown for c in res1.missing], "4567 が「4567.0」になり、4567.jpg があるのに欠けになった")

print("失敗 2：全角・空白・大文字小文字をそろえずにくらべた")
print(f"    台帳の「{LEDGER[2][0]}」と画像「ab-123.png」：そのまま {L.naive_key(LEDGER[2][0]) == L.image_key('ab-123.png', L.naive_key, False)}・そろえると {L.norm(LEDGER[2][0]) == L.image_key('ab-123.png')}")
check(LEDGER[2][0] in [c.shown for c in res1.missing] and L.norm(LEDGER[2][0]) == "AB-123", "全角の「ＡＢ－１２３ 」が、ab-123.png と結びつかなかった")

print("失敗 3：2 枚目の画像（_2）を、別の商品と見た")
print(f"    余り：{'・'.join(res1.extra)}")
check("AB-123_2.png" in res1.extra, "AB-123_2.png が余りに入った")

print("1回目：見るだけ（.xlsx）")
st, n, lines = run(ledger_file=src / "台帳.xlsx", output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "何も書き出さなかった")
check("欠け（台帳にあって画像がない）2 件・余り（画像があって台帳にない）3 枚" in lines
      and "  先頭の 0 が消えたかも：123（4 行目）↔ 00123.jpg" in lines and "  台帳で重複：AB-100（7 行目）" in lines,
      "欠けは 123 と CD-200、余りは 3 枚、123 は 00123.jpg かもしれないと出し、AB-100 の重複も出した")
check(any(l.startswith("  画像の確認：EF-300.png 小さい（400×300") for l in lines), "短い辺が 800 より小さい EF-300.png を出した")

print("2回目：報告の CSV を書き出す")
st, n, lines = run(ledger_file=src / "台帳.xlsx", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
rep = dst / L.REPORT
raw = rep.read_bytes()
txt = raw.decode("utf-8-sig")
for l in txt.splitlines():
    print("    " + l)
check(st == OK and n == 1 and raw.startswith(b"\xef\xbb\xbf") and "余り,,'=1+2.png,," in txt and ",=1+2.png" not in txt,
      "BOM つきの UTF-8 で書き、「=1+2.png」の頭に ' をつけた（Excel で式として動かない）")
check(digest(imgs) == before, "画像のフォルダは何も変わっていない（名前・中身とも）")

print("3回目：同じ台帳を CSV（UTF-8・BOM つき）で")
st, n, lines = run(ledger_file=src / "台帳.csv", output_folder=dst)
show(lines[:2] + [l for l in lines if "先頭の 0" in l])
check(st == OK and "欠け（台帳にあって画像がない）2 件・余り（画像があって台帳にない）3 枚" in lines
      and not any("先頭の 0" in l for l in lines), "結果は同じ。CSV の 123 は文字なので、0 のヒントは出ない")

print("4回目：下限を 0 にする（大きさを見ない）")
st, n, lines = run(ledger_file=src / "台帳.xlsx", min_side=0, output_folder=dst)
check(st == OK and not any("画像の確認" in l for l in lines), "画像の大きさの行が出なかった")

print("5回目：もう 1 回書き出す")
h0 = hashlib.sha256(raw).hexdigest()
st, n, lines = run(ledger_file=src / "台帳.xlsx", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "ledger-check (2).csv").exists() and hashlib.sha256(rep.read_bytes()).hexdigest() == h0,
      "上書きせず、別の名前にした（前の報告は変わっていない）")

print("6回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("保存先を選ばずに書き出す", {"ledger_file": src / "台帳.xlsx", "mode": "write"}),
                     ("DOCTYPE の入った台帳", {"ledger_file": src / "doctype.xlsx", "output_folder": dst}),
                     ("UTF-16 で DOCTYPE を書いた台帳", {"ledger_file": src / "utf16.xlsx", "output_folder": dst}),
                     ("展開すると 60MB になる台帳", {"ledger_file": src / "bomb.xlsx", "output_folder": dst}),
                     ("ZIP ではない .xlsx", {"ledger_file": src / "fake.xlsx", "output_folder": dst}),
                     ("見出しにない列", {"ledger_file": src / "台帳.xlsx", "column": "品番", "output_folder": dst})):
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing and digest(imgs) == before, "6 つとも断り、何も書き出さず、画像も変えなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（報告の CSV を表にした画像）
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
    rows = list(csv.reader(io.StringIO(txt, newline="")))
    out = Gimp.Image.new(1200, 630, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(out, None, "地", 0, 0, 1200, 630, "#FFFFFF")
    xs, colors = (36, 210, 390, 600, 700), {"欠け": "#C53D43", "余り": "#1F5FA8"}
    title = Gimp.TextLayer.new(out, "台帳と画像の突き合わせ（ledger-check.csv）", font, 34.0, Gimp.Unit.pixel())
    out.insert_layer(title, None, 0)
    title.set_color(Gegl.Color.new("#222222"))
    title.set_offsets(36, 22)
    for y, r in enumerate(rows):
        top = 100 + y * 62
        if y % 2 == 0:
            gimp_io.add_rect_layer(out, None, "帯", 20, top - 10, 1160, 62, "#F2EFEA")
        for x, v in zip(xs, r):
            size = next(z for z in (24, 20, 17, 14) if Gimp.text_get_extents_font(v or " ", float(z), font)[1] <= 1170 - x)
            t = Gimp.TextLayer.new(out, v or " ", font, float(size), Gimp.Unit.pixel())
            out.insert_layer(t, None, 0)
            t.set_color(Gegl.Color.new(colors.get(r[0], "#333333") if y else "#333333"))
            t.set_offsets(x, top)
    out.flatten()
    gimp_io.export_image(out, save / "step03-ledger.png", "png")
    out.delete()
print("GPM-TEST-OK")
