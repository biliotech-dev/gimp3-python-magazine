# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ2-20 色覚シミュレーションのレポート）
import hashlib, os, shutil, sys
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import Gegl
from gpm_core import cvd, gimp_io

PROC = "plug-in-gpm-cvd"
OK = Gimp.PDBStatusType.SUCCESS
ERR = Gimp.PDBStatusType.EXECUTION_ERROR
PNG = OUT / "cvd_png"
PNG.mkdir()
TAB = {"赤": "#D62728", "緑": "#2CA02C", "橙": "#FF7F0E", "青": "#1F77B4"}   # グラフのツールでよく使われる 4 色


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
    return r.index(0), [r.index(1)] + [list(r.index(i)) for i in range(2, 5)], None


def text(img, s, x, y, size, color):
    t = Gimp.TextLayer.new(img, s, Gimp.Font.get_by_name("Sans-serif"), float(size), Gimp.Unit.pixel())
    img.insert_layer(t, None, 0)
    t.set_color(Gegl.Color.new(color))
    t.set_offsets(x, y)
    return t


def chart():
    """棒グラフ（作り物）。凡例の文字は、棒と同じ色。"""
    img = Gimp.Image.new(900, 600, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "背景", 0, 0, 900, 600, "#FFFFFF")
    for i, (name, color) in enumerate(TAB.items()):
        hgt = [380, 300, 240, 160][i]
        gimp_io.add_rect_layer(img, None, name, 80 + i * 150, 520 - hgt, 110, hgt, color)
        text(img, ["Store A", "Store B", "Store C", "Store D"][i], 700, 80 + i * 50, 28, color)
    return img


def pixel(img, x, y):
    d = img.duplicate()
    d.flatten()
    b = bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8",
                                                 Gegl.AbyssPolicy.CLAMP))
    d.delete()
    return tuple(b)


def digest(img):
    return [(l.get_name(), l.get_visible(), l.get_offsets()[1:]) for l, _ in gimp_io.walk_all_layers(img)]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def show(lines):
    for t in lines:
        print("   ", t)


out = OUT / "cvd_out"
out.mkdir()

print("1回目：棒グラフ（赤・緑・橙・青）を、最初の値のまま（強さ 1.0・1 枚 480px・3型も）")
g = chart()
before = digest(g)
st, (rep, lines, pairs, saved), err = run(g, output_folder=out)
show(lines)
check(st == OK and saved == ["image-cvd.png"], "image-cvd.png を書き出した")
check(rep.get_width() == 2 * (480 + 16) + 16 and rep.get_height() == 16 + 2 * (320 + 40 + 16) + 40,
      "元の絵と 3 つの型を、2 列 2 段に並べた（1 枚 480x320px）")
check(any(t.startswith("2型（D型）：#D62728 と #2CA02C") for t in pairs) or
      any(t.startswith("2型（D型）：#2CA02C と #D62728") for t in pairs), "2型で、赤と緑が近く見えると知らせた")
check(any("1型（P型）" in t and "#2CA02C" in t and "#FF7F0E" in t for t in pairs), "1型で、緑と橙が近く見えると知らせた")
check(lines[-2] == cvd.DISCLAIMER, "最後に「目安」と書いた")
png = load(out / "image-cvd.png")
x0, y0 = 16, 16 + 40                       # 元の絵の左上
red_at = (x0 + round(130 * 480 / 900), y0 + round(400 * 480 / 900))   # 赤い棒の中
d_at = (16 + 480 + 16 + red_at[0] - 16, red_at[1])                   # 右の 2 つ目（1型）
got = pixel(png, *red_at), pixel(png, *d_at)
print("    書き出した PNG の赤い棒：元", cvd.hex_of(got[0]), "／1型", cvd.hex_of(got[1]),
      "／計算", cvd.hex_of(cvd.simulate((0xD6, 0x27, 0x28), "p")))
check(got[0] == (0xD6, 0x27, 0x28) and got[1] == cvd.simulate((0xD6, 0x27, 0x28), "p"),
      "書き出した PNG の色が、計算のとおり")
png.delete()
rep.delete()
check(digest(g) == before, "元の画像は変わっていない")

print("2回目（失敗1）：0〜255 の値のまま係数を掛ける")
red = (0xE6, 0x00, 0x12)
good, bad = cvd.simulate(red, "p"), cvd.simulate_naive(red, "p")
print("    #E60012 の 1型：直線の明るさに戻して計算", cvd.hex_of(good), "／そのまま掛ける", cvd.hex_of(bad))
print("    明るさ（L*）：元 %.0f／戻して計算 %.0f／そのまま %.0f" % (cvd.lab(red)[0], cvd.lab(good)[0], cvd.lab(bad)[0]))
check(cvd.lab(bad)[0] < cvd.lab(good)[0] - 15, "そのまま掛けると、赤がずっと暗く（黒に近く）なる")
gray = (0x80, 0x80, 0x80)
check(cvd.simulate(gray, "p") == gray and cvd.simulate(gray, "d") == gray, "灰色は、どちらでも灰色のまま（違いは色のあるところだけ）")

print("3回目（失敗2）：面積の少ない色まで数える")
small = g.duplicate()
w, h = cvd.fit(900, 600, 480)
gimp_io.flatten_onto(small, "#FFFFFF")
small.scale(w, h)
data = bytes(small.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8",
                                                     Gegl.AbyssPolicy.CLAMP))
small.delete()
all_colors = [c for c, s in cvd.palette(data, min_share=0, limit=10**6)]
few = [c for c, s in cvd.palette(data)]
n_all = sum(len(cvd.confusable(all_colors, k)) for k in "pdt")
n_few = sum(len(cvd.confusable(few, k)) for k in "pdt")
print(f"    数えた色：全部 {len(all_colors)} 色／面積 1% 以上 {len(few)} 色")
print(f"    近く見える組（各型 {cvd.MAX_PAIRS} 組まで）：全部の色で {n_all} 組／1% 以上の色で {n_few} 組")
check(len(all_colors) > 3 * len(few) and n_all > n_few, "全部の色だと、文字のふちのにじんだ色まで数えて、組が増える")

print("4回目（失敗3）：細い線の折れ線グラフ")
lines_img = Gimp.Image.new(900, 600, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(lines_img, None, "背景", 0, 0, 900, 600, "#FFFFFF")
for i, color in enumerate([TAB["赤"], TAB["緑"]]):
    for k in range(8):                                       # 階段のような線（太さ 4px）
        gimp_io.add_rect_layer(lines_img, None, f"線{i}-{k}a", 60 + k * 100, 200 + i * 160 - k * 15, 100, 4, color)
st, (rep, lines, pairs, saved_l), err = run(lines_img, output_folder=out, include_tritan=False)
rep.delete()
show(lines[1:2])
small = lines_img.duplicate()
small.flatten()
small.scale(*cvd.fit(900, 600, 480))
w, h = small.get_width(), small.get_height()
data = bytes(small.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8",
                                                     Gegl.AbyssPolicy.CLAMP))
small.delete()
px = [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]
def share(hex_):
    c = tuple(int(hex_[k:k + 2], 16) for k in (1, 3, 5))
    return sum(1 for q in px if cvd.delta_e(q, c) < 10) / len(px)
print("    縮めたあとの線の色（色差 10 未満）の面積：赤 %.2f%%／緑 %.2f%%" % (100 * share(TAB["赤"]), 100 * share(TAB["緑"])))
check(pairs == [] and lines[1].startswith("面積の多い色どうしで、とくに近く見える組は見つかりませんでした"),
      "線の色は面積が 1% に届かず、組として知らせない。そのかわり「目で確かめて」と出す")
lines_img.delete()

print("参考：3型を、1型・2型と同じ 1 枚の行列で計算すると")
VIENOT_T = (1.00000, 0.14461, -0.14461, 0.00000, 0.85924, 0.14076, -0.00000, 0.85924, 0.14076)  # libDaltonLens（3型には向かないと注意書きつき）
def vienot_t(c):
    r, g_, b = (cvd._lin(v) for v in c)
    return tuple(cvd._enc(x) for x in cvd._mul(VIENOT_T, r, g_, b))
for c in [(0x1F, 0x77, 0xB4), (0x17, 0xBE, 0xCF), (0xE6, 0x00, 0x12)]:
    print("    %s の 3型：1 枚の行列 %s／Brettel 1997 %s（色差 %.0f）" % (cvd.hex_of(c), cvd.hex_of(vienot_t(c)),
          cvd.hex_of(cvd.simulate(c, "t")), cvd.delta_e(vienot_t(c), cvd.simulate(c, "t"))))
check(cvd.delta_e(vienot_t((0x1F, 0x77, 0xB4)), cvd.simulate((0x1F, 0x77, 0xB4), "t")) > 15,
      "青では、2 つのやり方の結果がはっきり違う")

print("5回目：強さ 0.5・3型なし・透明のある画像")
t_img = Gimp.Image.new(400, 300, Gimp.ImageBaseType.RGB)
lay = Gimp.Layer.new(t_img, "絵", 400, 300, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
t_img.insert_layer(lay, None, 0)
lay.fill(Gimp.FillType.TRANSPARENT)
gimp_io.add_rect_layer(t_img, None, "赤", 50, 50, 120, 200, "#D62728")
gimp_io.add_rect_layer(t_img, None, "緑", 230, 50, 120, 200, "#2CA02C")
st, (rep, lines, pairs, saved), err = run(t_img, output_folder=out, severity=0.5, include_tritan=False)
show(lines[:1] + pairs)
check(rep.get_width() == 2 * (400 + 16) + 16 and rep.get_height() == 16 + 2 * (300 + 40 + 16) + 40,
      "元の絵と 2 つの型（3 枚）を 2 列に並べた。小さい画像は広げない")
check("強さ 0.5（異常3色覚の目安）" in lines[0] and "3型" not in lines[0], "強さ 0.5 で、3型は入れなかった")
check(pixel(rep, 16 + 10, 16 + 40 + 10) == (255, 255, 255), "透明のところは白にした")
check(cvd.simulate((0xD6, 0x27, 0x28), "d", 0.5) != cvd.simulate((0xD6, 0x27, 0x28), "d"), "強さ 0.5 は、1.0 と違う色になる")
rep.delete()

print("6回目：同じフォルダにもう一度（上書きしない）")
first = sha(out / "image-cvd.png")
st, (rep, lines, pairs, saved2), err = run(g, output_folder=out)
rep.delete()
print("    書き出し：", saved, saved2)
check(saved_l == ["image-cvd (2).png"] and saved == ["image-cvd (3).png"] and saved2 == ["image-cvd (4).png"],
      "2 回目から「 (2)」「 (3)」「 (4)」をつけた")
check(sha(out / "image-cvd.png") == first, "前のファイルは変わっていない")

print("7回目：断るもの")
n_images = len(Gimp.get_images())
st, r, err = run(g)
check(st == ERR, f"フォルダを選んでいないは断った（{err}）")
link = OUT / "cvd_link"
link.symlink_to(out)
st, r, err = run(g, output_folder=link)
check(st == ERR, f"リンクのフォルダには書き出さない（{err}）")
hidden = chart()
for l in hidden.get_layers():
    l.set_visible(False)
st, r, err = run(hidden, output_folder=out)
check(st == ERR, f"見えているレイヤーがなければ断った（{err}）")
hidden.delete()
check(len(Gimp.get_images()) == n_images, "断ったときは、作りかけの画像を残していない")
check(sorted(x.name for x in out.iterdir()) == ["image-cvd (2).png", "image-cvd (3).png", "image-cvd (4).png", "image-cvd.png"],
      "断ったときは、何も書いていない")
check(digest(g) == before, "元の画像は変わっていない（レイヤーの数・見え方・位置）")

if os.environ.get("GPM_SAVE_IMAGES"):              # 記事の画像を作り直すときだけ
    shutil.copy2(out / "image-cvd.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step02-cvd-report.png")
    shutil.copy2(out / "image-cvd (2).png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step02-cvd-lines.png")
print("GPM-TEST-OK")
