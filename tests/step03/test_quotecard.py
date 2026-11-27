# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-52 引用カード）。AI は使わない
import os, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import contrast, gimp_io, quotecard as Q, textfit
PROC = "plug-in-gpm-quotecard"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("quotecard")
FONT = "Noto Sans CJK JP Regular"
QUOTE = "わからないと言えた日から、勉強はちゃんと前に進みはじめるのです。"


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
        return r.index(0), "", [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2))


if Gimp.Font.get_by_name(FONT) is None:
    skip(f"書体 {FONT} がありません")
font = Gimp.Font.get_by_name(FONT)
measure = lambda s, z: Gimp.text_get_extents_font(s, float(z), font)[1]
body, foot = Q.boxes(1080, 1080)

print("失敗 1：折り返しを、幅いっぱいまで詰めただけにした")
size = 0
for z in range(Q.MAX_SIZE, Q.MIN_SIZE - 1, -1):          # 最後の行が短くなる、いちばん大きい大きさを探す
    naive, _ = textfit.wrap(QUOTE, body.w, lambda t: measure(t, z))
    if Q.is_short(naive) and len(naive) * z * Q.LINE_GAP <= body.h:
        size = z
        break
good, w = Q.balance(QUOTE, body.w, lambda t: measure(t, size))
print(f"    {size}px・枠の幅 {body.w}px で詰めた：" + " / ".join(naive))
print(f"    幅を {w:.0f}px にして折り返し直した：" + " / ".join(good))
check(size and Q.is_short(naive) and not Q.is_short(good) and len(good) == len(naive), "最後の行の 1〜2 文字が、前の行と並んだ")

print("失敗 2：地と字の色を、見た目だけで決めた（薄い黄色の地に白い字）")
r = contrast.ratio((0xFF, 0xF5, 0x9D), (0xFF, 0xFF, 0xFF))
st, _n, lines = run(quote=QUOTE, theme="custom", bg_color="#FFF59D", text_color="#FFFFFF")
print(f"    コントラスト比 {contrast.shown(r)}")
print("    " + lines[0])
check(st != OK and r < 4.5, "4.5 より小さい組み合わせは断った")

print("失敗 3：貼りつけた文を、そのまま使った")
pasted = "わからないと\r\n言えた日から、\u200b勉強は\r\n\r\n\r\n前に進みます。"
img = Gimp.Image.new(1080, 1080, Gimp.ImageBaseType.RGB)
raw = Gimp.TextLayer.new(img, pasted, font, 60, Gimp.Unit.pixel())
img.insert_layer(raw, None, 0)
cleaned = Q.clean(pasted)
fixed = Gimp.TextLayer.new(img, cleaned, font, 60, Gimp.Unit.pixel())
img.insert_layer(fixed, None, 0)
print(f"    そのまま：{len(pasted)} 文字・{ascii(pasted[6:9])} ほか・高さ {raw.get_height()}px")
print(f"    整えたあと：{len(cleaned)} 文字・高さ {fixed.get_height()}px")
check(raw.get_height() > fixed.get_height() and "\r" not in cleaned and "\u200b" not in cleaned,
      "改行のゆれと見えない文字を取ると、行が増えなくなった")
img.delete()

print("1回目：見るだけ")
before = sorted(p.name for p in dst.iterdir())
st, name, lines = run(quote=QUOTE, name="塾の先生")
for l in lines:
    print("   ", l)
check(st == OK and name == "" and sorted(p.name for p in dst.iterdir()) == before, "見るだけでは、何も書き出さなかった")
check("行の頭の「、。」」：なし" in lines, "行の頭に「、。」」を置かなかった")

print("2回目：作って書き出す（正方形・紙の配色）")
st, name, lines = run(quote=QUOTE, name="塾の先生", mode="write")
print("   ", lines[-1])
data = (dst / name).read_bytes()
img = load(dst / name)
px = bytes(img.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(5, 5, 1, 1), 1.0, "R'G'B'A u8", Gegl.AbyssPolicy.NONE))
print(f"    {name}：{img.get_width()}×{img.get_height()}・すみの色 #{px[0]:02X}{px[1]:02X}{px[2]:02X}")
check(st == OK and (img.get_width(), img.get_height()) == (1080, 1080) and px[:3] == bytes.fromhex("FAF6EE"),
      "1080×1080 の画像を、紙の地の色で書き出した")
check(b"eXIf" not in data and b"iTXt" not in data and b"tEXt" not in data, "PNG に、メタデータのかたまりを入れなかった")
img.delete()

print("3回目：文のファイルから（改行あり・夜の配色・縦長）")
qf = src / "quote.txt"
qf.write_text("わからないと言えた日から、\n勉強は前に進みます。\n", encoding="utf-8")
st, name2, lines = run(quote_file=qf, theme="night", size="portrait", mode="write", file_name="夜")
for l in lines:
    print("   ", l)
check(st == OK and name2 == "夜.png" and "1 行目：わからないと言えた日から、" in lines, "ファイルの改行のところで、行を分けた")

print("4回目：同じ名前でもう 1 回")
st, name3, _ = run(quote=QUOTE, name="塾の先生", mode="write")
print(f"    {name} → {name3}")
check(name3 == "引用カード (2).png" and (dst / name).read_bytes() == data, "上書きせず、別の名前にした")

print("5回目：断る場面")
sj = src / "sjis.txt"
sj.write_bytes("わからない".encode("shift_jis"))
big = src / "big.txt"
big.write_text("あ" * 2000, encoding="utf-8")
link = src / "link.txt"
link.symlink_to(qf)
cases = {
    "向きを変える文字": dict(quote="右から\u202e左へ"),
    "201 文字": dict(quote="あ" * 201),
    "Shift_JIS のファイル": dict(quote_file=sj),
    "4KB より大きいファイル": dict(quote_file=big),
    "リンク": dict(quote_file=link),
    "空の文": dict(quote="  "),
}
res = []
for label, props in cases.items():
    st, _n, lines = run(mode="write", **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == ["夜.png", "引用カード (2).png", "引用カード.png"],
      "6 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    import shutil
    shutil.copy2(dst / "引用カード.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-quotecard.png")
print("GPM-TEST-OK")
