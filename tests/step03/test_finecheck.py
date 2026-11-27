# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-63 印刷の細かい検査）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, os, struct, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import finecheck as F, gimp_io
PROC = "plug-in-gpm-finecheck"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("finecheck")
FMT = "R'G'B'A u8"
PPI = 350.0
W, H = round(91 * PPI / 25.4), round(55 * PPI / 25.4)          # 名刺 91×55mm を 350ppi で
CMYK = Path("/usr/share/color/icc/ghostscript/default_cmyk.icc")    # テスト用（Ghostscript に入っている CMYK のプロファイル）
SRGB = Path("/usr/share/color/icc/ghostscript/srgb.icc")
FONT = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")


def run(image, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", [])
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


def text(img, s, pt, color, x, y):
    lay = Gimp.TextLayer.new(img, s, FONT, F.pt_to_px(pt, PPI), Gimp.Unit.pixel())
    img.insert_layer(lay, None, 0)
    lay.set_color(Gegl.Color.new(color))
    lay.set_offsets(x, y)
    lay.set_name(s)
    return lay


def stroke(img, layer, pts, width_pt, color="#000000"):
    """GIMP のパスに、アンチエイリアスつきの線を引く（太さは pt で決める）。"""
    path = Gimp.Path.new(img, "線")
    img.insert_path(path, None, 0)
    flat = []
    for x, y in pts:
        flat += [x, y, x, y, x, y]
    path.stroke_new_from_points(Gimp.PathStrokeType.BEZIER, flat, False)
    Gimp.context_push()
    Gimp.context_set_antialias(True)
    Gimp.context_set_foreground(Gegl.Color.new(color))
    Gimp.context_set_stroke_method(Gimp.StrokeMethod.LINE)
    Gimp.context_set_line_width(F.pt_to_px(width_pt, PPI))
    Gimp.context_set_line_width_unit(Gimp.Unit.pixel())
    layer.edit_stroke_item(path)
    Gimp.context_pop()
    img.remove_path(path)


def card(ppi=PPI):
    """名刺の絵：名前 18pt・住所 7pt（どちらも RGB の真っ黒）・注意書き 24px（濃いグレー）・青い肩書き 9pt と、
    0.5pt の枠・0.2pt の横線・0.1pt の斜めの線（どれもアンチエイリアスつき）。"""
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    img.set_resolution(ppi, ppi)
    bg = Gimp.Layer.new(img, "紙", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    Gimp.context_push()
    Gimp.context_set_background(Gegl.Color.new("#FFFFFF"))
    bg.fill(Gimp.FillType.BACKGROUND)
    Gimp.context_pop()
    stroke(img, bg, [(40.5, 40.5), (W - 40.5, 40.5), (W - 40.5, H - 40.5), (40.5, H - 40.5), (40.5, 40.5)], 0.5)
    stroke(img, bg, [(120, 330.3), (1130, 330.3)], 0.2)
    stroke(img, bg, [(700, 560), (1130, 690)], 0.1)
    text(img, "山田 花子", 18, "#000000", 120, 150)
    text(img, "東京都千代田区1-2-3", 7, "#000000", 120, 380)
    text(img, "※この名刺は見本です", 24 * 72 / PPI, "#333333", 120, 620)
    text(img, "デザイン部", 9, "#1F5FA8", 120, 470)
    img.clean_all()
    return img


def chunks(path):
    raw, kinds, i = Path(path).read_bytes(), [], 8
    while i < len(raw):
        n, t = struct.unpack(">I4s", raw[i:i + 8])
        kinds.append(t.decode())
        i += 12 + n
    return sorted(set(kinds))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


def pixel(path, x, y):
    im = load(path)
    v = bytes(im.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, FMT, Gegl.AbyssPolicy.NONE))[:3]
    im.delete()
    return "#" + v.hex().upper()


def ink_of(img):
    dup = img.duplicate()
    dup.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    lay = dup.get_layers()[0]
    raw = bytes(lay.get_buffer().get(Gegl.Rectangle.new(0, 0, W, H), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    dup.delete()
    return F.ink_bytes(raw)


print("0回目：環境設定と、テストの名刺")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
img = card()
print(f"    名刺 91×55mm・{PPI:g}ppi → {W}×{H} 画素。CMYK のプロファイル：{CMYK.name}")
check(all(prefs.values()) and FONT is not None and CMYK.exists(), "メタデータを 5 つとも「書き出す」に決め、書体と CMYK のプロファイルがある")

print("失敗 1：文字の大きさを、画素の数で決めた")
px = 24.0
print(f"    注意書き：{px:.0f}px → 画面の目安（12px 以上）では {'読める' if F.naive_px_ok(px) else '小さい'}・{PPI:g}ppi で印刷すると {F.px_to_pt(px, PPI):.1f}pt（{F.px_to_mm(px, PPI):.2f}mm）")
check(F.naive_px_ok(px) and F.px_to_pt(px, PPI) < 6, "24px は画面では大きく見えるが、印刷では 6pt より小さかった")

print("失敗 2：濃い画素だけを線として数えた")
ink = ink_of(img)
lim = F.pt_to_px(0.3, PPI)
naive = F.thin_regions(F.naive_dark_only(ink), W, H, lim)
good = F.thin_regions(ink, W, H, lim)
def where(rs):
    return "・".join(f"{r.box[0]},{r.box[1]}（{r.box[2]}×{r.box[3]}）" for r in rs)


def hits(rs, x, y):
    return any(r.box[0] <= x < r.box[0] + r.box[2] and r.box[1] <= y < r.box[1] + r.box[3] for r in rs)


print(f"    濃さ 50% 以上の画素だけ：{len(naive)} か所：{where(naive)}")
print(f"    0.5pt の枠（上の辺）を細いと言った：{hits(naive, 600, 40)}・0.1pt の斜めの線を見つけた：{hits(naive, 701, 561)}")
check(hits(naive, 600, 40) and not hits(naive, 701, 561), "0.5pt の枠を「細い」と言い、0.1pt の斜めの線は見落とした")

print("失敗 3：RGB の真っ黒を、K だけの黒だと思った")
proc = Gimp.ColorProfile.new_from_file(Gio.File.new_for_path(str(CMYK)))
space = proc.get_space(Gimp.ColorRenderingIntent.RELATIVE_COLORIMETRIC)
from gi.repository import Babl
col = Gegl.Color.new("black")
col.set_bytes(Babl.format("R'G'B' u8"), GLib.Bytes.new(b"\x00\x00\x00"))
cmyk = struct.unpack("<4f", bytes(col.get_bytes(Babl.format_with_space("CMYK float", space)).get_data()))
n, kind = F.black_kind(cmyk)
print(f"    (0,0,0) を K100 と見る：{F.naive_is_k100((0, 0, 0))}・プロファイルで直すと：{kind}")
check(F.naive_is_k100((0, 0, 0)) and n == 4, "RGB の真っ黒は、プロファイルで直すと 4 色を重ねた黒だった")

print("1回目：見るだけ（CMYK のプロファイルあり）")
dirty = img.is_dirty()
nlay = len(img.get_layers())
st, nw, lines = run(img, cmyk_profile=CMYK, output_folder=dst)
show(lines)
L1 = lines
check(st == OK and nw == 0 and not any(dst.iterdir()), "何も書き出さなかった")
check(any(l.startswith("× 文字「※この名刺は見本です」") for l in lines)
      and any(l.startswith("△ 文字「東京都千代田区1-2-3」") and "4 色" in l for l in lines)
      and any(l.startswith("○ 文字「山田 花子」") for l in lines) and any(l.startswith("○ 文字「デザイン部」") for l in lines),
      "4.9pt の注意書きは ×、7pt の住所は 4 色の黒で △、18pt の名前と青い肩書きは ○")
thin = [l for l in lines if l.startswith("  ・位置")]
check(any(l.startswith("△ 細い線") for l in lines) and hits(good, 600, 330) and hits(good, 701, 561) and not hits(good, 600, 40)
      and all(hits([r], 600, 330) or hits([r], 701, 561) or r.box[1] >= 620 for r in good),
      "0.2pt の横線と 0.1pt の斜めの線を出し、0.5pt の枠は出さなかった（ほかは 4.9pt の注意書きの中の細い所）")

print("2回目：プロファイルなし")
st, nw, lines = run(img, output_folder=dst)
show([l for l in lines if "黒" in l or l.startswith("△ 文字")])
check(st == OK and any(l.startswith("－ 黒の種類") for l in lines) and not any("4 色" in l for l in lines),
      "黒の種類は「測っていない」と出し、勝手に決めなかった")

print("3回目：印をつけた画像を書き出す")
st, nw, lines = run(img, cmyk_profile=CMYK, output_folder=dst, mode="mark")
show([l for l in lines if l.startswith("→")])
png = dst / F.REPORT
kinds = chunks(png)
print(f"    PNG の中の種類：{' '.join(kinds)}")
reg = next(r.box for r in good if hits([r], 600, 330))
edge = pixel(png, max(0, reg[0] - 6) + 1, max(0, reg[1] - 6) + 1)
print(f"    1 か所めの枠の色：{edge}")
check(st == OK and nw == 1 and edge == "#E0201B", "細い線のまわりに赤い枠を描いた")
check(not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"} and img.is_dirty() == dirty and len(img.get_layers()) == nlay,
      "PNG に Exif・XMP・文字の情報は入らず、開いている画像も変わっていない")

print("4回目：目安を変える（文字 4pt・線 0.1pt）")
st, nw, lines = run(img, min_pt=4.0, line_pt=0.1, cmyk_profile=CMYK, output_folder=dst)
show([l for l in lines if l.startswith(("×", "△ 細い線", "  ・位置"))])
check(st == OK and not any(l.startswith("×") for l in lines) and len([l for l in lines if l.startswith("  ・位置")]) == 1,
      "4.9pt の注意書きは × でなくなり、細い線は 0.1pt の斜めの線の 1 か所だけになった")

print("5回目：もう 1 回書き出す")
before = sha(png)
st, nw, lines = run(img, cmyk_profile=CMYK, output_folder=dst, mode="mark")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "finecheck (2).png").exists() and sha(png) == before, "上書きせず、別の名前にした（前の画像は変わっていない）")

print("6回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
noticc = src / "not-icc.icc"
noticc.write_text("ICC ではない文字のファイル", encoding="utf-8")
link = src / "link-cmyk.icc"                                            # 中身は正しい CMYK のプロファイル（リンクの先）
link.symlink_to(CMYK)
low = card(ppi=30.0)
big = Gimp.Image.new(4600, 4400, Gimp.ImageBaseType.RGB)                 # 2024 万画素（上限 2000 万）
big.set_resolution(PPI, PPI)
big.insert_layer(Gimp.Layer.new(big, "紙", 4600, 4400, Gimp.ImageType.RGB_IMAGE, 100, Gimp.LayerMode.NORMAL), None, 0)
res = []
for label, im, props in (("保存先を選ばずに書き出す", img, {"mode": "mark"}),
                         ("RGB のプロファイルを CMYK として選んだ", img, {"cmyk_profile": SRGB, "output_folder": dst}),
                         ("ICC ではないファイル", img, {"cmyk_profile": noticc, "output_folder": dst}),
                         ("CMYK のプロファイルへのリンク", img, {"cmyk_profile": link, "output_folder": dst}),
                         ("解像度が 30ppi の画像", low, {"output_folder": dst}),
                         ("4600×4400 の画像", big, {"output_folder": dst})):
    st, nw, lines = run(im, **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing, "6 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（3回目に書き出した、印つきの名刺）
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    out = load(png)
    gimp_io.export_image(out, save / "step03-finecheck.png", "png")
    out.delete()
img.delete()
low.delete()
big.delete()
print("GPM-TEST-OK")
