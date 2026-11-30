# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-24 フレームに画像をはめる）。AI ではない手元の操作だけ
import os, shutil, struct, sys, time, zlib
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import framefit, gimp_io
PROC = "plug-in-gpm-frame"
OK = Gimp.PDBStatusType.SUCCESS
if not hasattr(Gimp, "LinkLayer"):
    skip("この GIMP にはリンクレイヤーがありません（3.2 から）")
BASE = OUT / "frame"
BASE.mkdir(parents=True, exist_ok=True)


def run(image, drawables, **props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    cfg.set_property("image", image)
    cfg.set_core_object_array("drawables", drawables)
    for k, v in props.items():
        if isinstance(v, Path):
            v = Gio.File.new_for_path(str(v))
        cfg.set_property(k.replace("_", "-"), v)
    r = proc.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), list(r.index(1))


def fill_sel(img, layer, color):
    Gimp.context_push()
    Gimp.context_set_foreground(Gegl.Color.new(color))
    layer.edit_fill(Gimp.FillType.FOREGROUND)
    Gimp.context_pop()


def make_photo(path):
    """640×480 の風景：青い空・真ん中の黄色い太陽・下の緑の丘。"""
    im = Gimp.Image.new(640, 480, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(im, "風景", 640, 480, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    im.insert_layer(l, None, 0)
    Gimp.Selection.all(im)
    fill_sel(im, l, "#5dade2")
    im.select_ellipse(Gimp.ChannelOps.REPLACE, 270, 190, 100, 100)
    fill_sel(im, l, "#f4d03f")
    im.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 380, 640, 100)
    fill_sel(im, l, "#27ae60")
    Gimp.Selection.none(im)
    gimp_io.export_image(im, path, "png")
    im.delete()


def make_checker(path):
    """120×80：左半分が黒、右半分が白。"""
    im = Gimp.Image.new(120, 80, Gimp.ImageBaseType.RGB)
    l = Gimp.Layer.new(im, "白黒", 120, 80, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    im.insert_layer(l, None, 0)
    Gimp.Selection.all(im)
    fill_sel(im, l, "#ffffff")
    im.select_rectangle(Gimp.ChannelOps.REPLACE, 0, 0, 60, 80)
    fill_sel(im, l, "#000000")
    Gimp.Selection.none(im)
    gimp_io.export_image(im, path, "png")
    im.delete()


def bw_png(path, side, depth=1, color=0, height=None):
    """side×side の PNG（既定は白黒の 1 ビット）。中身は全部 0 なので、ファイルはとても小さい（圧縮爆弾の形）。"""
    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    h = height or side
    ch = {0: 1, 2: 3, 4: 2, 6: 4}[color]
    z, row, parts = zlib.compressobj(9 if depth == 1 else 1), b"\x00" * (1 + (side * ch * depth + 7) // 8), []
    for i in range(0, h, 1000):
        parts.append(z.compress(row * min(1000, h - i)))
    parts.append(z.flush())
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, h, depth, color, 0, 0, 0))
                     + chunk(b"IDAT", b"".join(parts)) + chunk(b"IEND", b""))


def core_mem_mb():
    """GIMP 本体（このテストを動かしているプロセスの親）の、いちばん多かったときのメモリ（VmHWM）。"""
    for line in open(f"/proc/{os.getppid()}/status", encoding="utf-8"):
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) // 1024
    return -1


def scene(w=800, h=500):
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    bg = Gimp.Layer.new(img, "背景", w, h, Gimp.ImageType.RGB_IMAGE, 100.0, Gimp.LayerMode.NORMAL)
    img.insert_layer(bg, None, 0)
    bg.fill(Gimp.FillType.WHITE)
    return img, bg


def flat(img):
    d = img.duplicate()
    m = d.merge_visible_layers(Gimp.MergeType.CLIP_TO_IMAGE)
    w, h = m.get_width(), m.get_height()
    px = bytes(m.get_buffer().get(Gegl.Rectangle.new(0, 0, w, h), 1.0, "R'G'B' u8", Gegl.AbyssPolicy.NONE))
    d.delete()
    return w, px


def color(img, x, y):
    w, px = flat(img)
    i = (y * w + x) * 3
    return "#%02x%02x%02x" % tuple(px[i:i + 3])


def drawn_box(img):
    """白でない画素を囲む四角（ぜんぶ合わせた見た目で）。"""
    w, px = flat(img)
    h = len(px) // 3 // w
    xs, ys = [], []
    for i in range(w * h):
        if px[i * 3:i * 3 + 3] != b"\xff\xff\xff":
            xs.append(i % w)
            ys.append(i // w)
    return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def sel(img):
    _ok, nonempty, x1, y1, x2, y2 = Gimp.Selection.bounds(img)
    return "なし" if not nonempty else f"({x1}, {y1})-({x2}, {y2})"


SORA, SMALL = BASE / "sora.png", BASE / "chiisai.png"
make_photo(SORA)
make_checker(SMALL)
print("はめる画像：sora.png（640×480 の風景：青い空・真ん中の黄色い太陽・緑の丘）")
print("1回目：800×500 の白い画像の、丸い選択範囲 (100, 100)-(400, 400) に「うめる」・リンクレイヤーで")
IMG, bg = scene()
IMG.select_ellipse(Gimp.ChannelOps.REPLACE, 100, 100, 300, 300)
st, lines = run(IMG, [bg], file=SORA)
for t in lines:
    print("   ", t)
layers = IMG.get_layers()
grp = layers[0]
pic = grp.get_children()[0] if grp.is_group_layer() else None
print(f"    レイヤー（上から）：{grp.get_name()}（中に {pic.get_name()}）・{layers[1].get_name()}")
check(st == OK and grp.is_group_layer() and layers[1] == bg and isinstance(pic, Gimp.LinkLayer),
      "背景のすぐ上に、グループを足し、その中にリンクレイヤーで画像を入れた")
print(f"    画像の大きさと位置：{pic.get_width()}×{pic.get_height()}・({pic.get_offsets()[1]}, {pic.get_offsets()[2]})")
check((pic.get_width(), pic.get_height(), pic.get_offsets()[1], pic.get_offsets()[2]) == (400, 300, 50, 100),
      "縦横の比のまま 400×300 にして、枠の真ん中に合わせた")
check(grp.get_mask() is not None and pic.get_mask() is None, "枠の形は、画像ではなくグループのマスクにした")
print(f"    枠の真ん中 (250, 250)：{color(IMG, 250, 250)}・枠の四角の角 (105, 105)：{color(IMG, 105, 105)}・枠の外 (90, 250)：{color(IMG, 90, 250)}")
check(color(IMG, 250, 250) == "#f4d03f" and color(IMG, 105, 105) == "#ffffff" and color(IMG, 90, 250) == "#ffffff",
      "丸い枠の中だけに画像が見える（太陽が真ん中）")
check(sel(IMG) == "(100, 100)-(400, 400)", "選択範囲は変えていない")
menu = list(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths())
print(f"    メニューの場所：{menu}")
check(menu == ["<Image>/Layer/GPM"], "新しいレイヤーを足すツールなので、メニューは「レイヤー」")

print("2回目：四角い選択範囲 (450, 100)-(750, 400) に「おさめる」・コピーで")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 450, 100, 300, 300)
st, lines = run(IMG, [bg], file=SORA, mode="contain", link=False)
for t in lines:
    print("   ", t)
g2 = IMG.get_layers()[-2]
p2 = g2.get_children()[0]
check(st == OK and not isinstance(p2, Gimp.LinkLayer) and (p2.get_width(), p2.get_height()) == (300, 225),
      "コピーで入れ、全部が見えるように 300×225 にした")
print(f"    枠の上の端 (600, 110)：{color(IMG, 600, 110)}・真ん中 (600, 250)：{color(IMG, 600, 250)}")
check(color(IMG, 600, 110) == "#ffffff" and color(IMG, 600, 250) == "#f4d03f", "上と下にすき間が残り、真ん中に太陽")
IMG.delete()

print("3回目：断る場面")
IMG, bg = scene()
IMG.select_ellipse(Gimp.ChannelOps.REPLACE, 100, 100, 300, 300)
n0 = len(IMG.get_layers())
txt = BASE / "memo.txt"
txt.write_text("not an image", encoding="utf-8")
lnk = BASE / "link.png"
lnk.symlink_to(SORA)
fold = BASE / "folder.png"
fold.mkdir()
for label, f in (("文字のファイル", txt), ("リンクのファイル", lnk), ("フォルダ", fold), ("ないファイル", BASE / "nai.png")):
    st, lines = run(IMG, [bg], file=f)
    who = "GIMP がファイルの引数の確かめで" if st == Gimp.PDBStatusType.CALLING_ERROR else "このツールが"
    print(f"    {label}（{who}断った）： {lines[0][:60]}")
    check(st != OK, f"{label}は断った")
fake = BASE / "fake.png"
fake.write_text("not an image", encoding="utf-8")
broken = BASE / "broken.png"
broken.write_bytes(SORA.read_bytes()[:33] + b"\x00\x00\x00\x10IDAT" + b"\xde\xad\xbe\xef" * 4 + b"\x00" * 4)
for label, f in (("中身が文字の fake.png", fake), ("見出しは正しく、中身が壊れた broken.png", broken)):
    st, lines = run(IMG, [bg], file=f)
    print(f"    {label}： {lines[0]}")
    check(st != OK and "画像として読めませんでした" in lines[0] and "NULL" not in lines[0],
          f"{label} は、分かる言葉で断った")
print("    縦横がとても大きい白黒の PNG（圧縮爆弾の形）：")
for side in (40000, 30000):
    big = BASE / f"bw{side}.png"
    bw_png(big, side)
    m0, t0 = core_mem_mb(), time.monotonic()
    st, lines = run(IMG, [bg], file=big)
    dt, m1 = time.monotonic() - t0, core_mem_mb()
    print(f"    {side}×{side}（{big.stat().st_size // 1024}KB）： {lines[0]}")
    print(f"      かかった時間 {dt:.1f} 秒・GIMP 本体のメモリの最大の増え方 {m1 - m0}MB")
    check(st != OK and "GIMP で開く前に断りました" in lines[0] and m1 - m0 < 200 and dt < 5,
          f"{side}×{side} は、GIMP が読みこむ前に断った（メモリはほとんど増えない）")
    big.unlink()
print("    1 億画素ちょうどでも、1 画素のバイト数が多い PNG（GIMP が読むときのメモリの目安で断る）：")
big = BASE / "d16rgba.png"
bw_png(big, 10000, 16, 6)
m0, t0 = core_mem_mb(), time.monotonic()
st, lines = run(IMG, [bg], file=big)
dt, m1 = time.monotonic() - t0, core_mem_mb()
print(f"    10000×10000 の 16 ビット RGBA（{big.stat().st_size // 1024}KB）： {lines[0]}")
print(f"      かかった時間 {dt:.1f} 秒・GIMP 本体のメモリの最大の増え方 {m1 - m0}MB")
check(st != OK and "512MiB まで" in lines[0] and m1 - m0 < 200 and dt < 5,
      "16 ビット RGBA の 1 億画素（約 800MB）は、GIMP が読みこむ前に断った")
big.unlink()
mixed = BASE / "mixed.tif"                 # 1 ページ目は 100×100 の 8 ビットのグレー、2 ページ目は 9000×9000 の 16 ビット RGBA


def tiff_page(w, h, bits, spp):
    return struct.pack("<H", 4) + b"".join(struct.pack("<HHI", t, 3, 1) + struct.pack("<HH", v, 0)
                                           for t, v in ((256, w), (257, h), (258, bits), (277, spp)))


mixed.write_bytes(b"II*\x00" + struct.pack("<I", 8) + tiff_page(100, 100, 8, 1) + struct.pack("<I", 62)
                  + tiff_page(9000, 9000, 16, 4) + struct.pack("<I", 0))
st, lines = run(IMG, [bg], file=mixed)
print(f"    2 ページ目だけ 16 ビット RGBA の TIFF（mixed.tif）： {lines[0]}")
check(st != OK and "ページごとに数えて約 648MB" in lines[0],
      "TIFF はページごとに数えた（1 ページ目の値だけなら約 81MB に見えて通っていた）")
cut = BASE / "cut.png"
cut.write_bytes(SORA.read_bytes()[:20])
st, lines = run(IMG, [bg], file=cut)
print(f"    20 バイトで切れた cut.png： {lines[0]}")
check(st != OK and "途中で切れています" in lines[0] and "unpack" not in lines[0], "途中で切れた PNG は、分かる言葉で断った")
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 10, 10, 3, 3)
st, lines = run(IMG, [bg], file=SORA)
print("    3×3 の枠：", lines[0])
check(st != OK, "小さすぎる枠は断った")
Gimp.Selection.none(IMG)
st, lines = run(IMG, [bg], file=SORA)
print("    選択範囲なし：", lines[0])
check(st != OK, "枠（選択範囲）がないときは断った")
check(len(IMG.get_layers()) == n0, "断ったときは、レイヤーを足していない")
IMG.delete()

print("4回目：リンクレイヤーのまま XCF に保存して、中を見る")
xd = BASE / "xcf"
shutil.rmtree(xd, ignore_errors=True)
(xd / "pics").mkdir(parents=True)
src = xd / "pics" / "sora.png"
shutil.copy2(SORA, src)
IMG, bg = scene()
IMG.select_ellipse(Gimp.ChannelOps.REPLACE, 100, 100, 300, 300)
st, lines = run(IMG, [bg], file=src)
Gimp.Selection.none(IMG)
xcf = xd / "frame.xcf"
Gimp.file_save(Gimp.RunMode.NONINTERACTIVE, IMG, Gio.File.new_for_path(str(xcf)), None)
data = xcf.read_bytes()
rel, absp = b"pics/sora.png" in data, str(xd).encode() in data or b"file://" in data
print(f"    XCF の中：「pics/sora.png」{'あり' if rel else 'なし'}・絶対パスと「file://」は{'あり' if absp else 'なし'}")
IMG.delete()
src.unlink()
im2 = Gimp.file_load(Gimp.RunMode.NONINTERACTIVE, Gio.File.new_for_path(str(xcf)))
c = color(im2, 250, 250)
print(f"    元の画像を消してから XCF を開くと：枠の真ん中 (250, 250) の色 {c}")
check(st == OK and rel and not absp and c == "#f4d03f",
      "XCF には XCF から見た相対パスが入り、元の画像を消しても、保存したときの絵が出た")
im2.delete()

print("失敗 1：「おさめる」だけで作った")
for mode in ("contain", "cover"):
    w, h, dx, dy, s = framefit.fit(640, 480, 300, 300, mode)
    gx, gy = framefit.gap(w, h, 300, 300)
    print(f"    300×300 の枠に「{framefit.LABELS[mode]}」：{w}×{h}・すき間 横 {gx}・縦 {gy} 画素")

print("失敗 2：枠の形を、画像のレイヤーのマスクにした")
IMG, bg = scene()
IMG.select_ellipse(Gimp.ChannelOps.REPLACE, 100, 100, 300, 300)
raw = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, IMG, Gio.File.new_for_path(str(SORA)))
IMG.insert_layer(raw, None, 0)
raw.scale(400, 300, False)
raw.set_offsets(50, 100)
raw.add_mask(raw.create_mask(Gimp.AddMaskType.SELECTION))
b0 = drawn_box(IMG)
raw.set_offsets(90, 100)                        # 画像を右へ 40 画素ずらして、見せる場所を変えたい
b1 = drawn_box(IMG)
print(f"    画像のマスク：ずらす前 {b0}・画像を右へ 40 ずらすと {b1}")
IMG.remove_layer(raw)
st, lines = run(IMG, [bg], file=SORA)
inner = IMG.get_layers()[0].get_children()[0]
c0 = drawn_box(IMG)
inner.set_offsets(inner.get_offsets()[1] + 40, inner.get_offsets()[2])
c1 = drawn_box(IMG)
print(f"    グループのマスク：ずらす前 {c0}・画像を右へ 40 ずらすと {c1}・枠の真ん中 (250, 250)：{color(IMG, 250, 250)}")
check(b1[0] - b0[0] == 40 and c1 == c0 and color(IMG, 250, 250) == "#5dade2", "画像のマスクだと枠も動く。グループのマスクなら、枠は動かず中の画像だけ動く（真ん中が太陽から空に）")
IMG.delete()

print("失敗 3：小さい画像を、黙って引きのばした")
IMG, bg = scene()
IMG.select_rectangle(Gimp.ChannelOps.REPLACE, 100, 100, 300, 300)
st, lines = run(IMG, [bg], file=SMALL)
for t in lines:
    print("   ", t)
w, px = flat(IMG)
row = [px[(250 * w + x) * 3] for x in range(100, 400)]
blur = sum(1 for v in row if v not in (0, 255))
print(f"    境目のにじんだ画素（y=250 の 1 行）：元の画像 0 個・はめたあと {blur} 個")
check(st == OK and any("3.75 倍に引きのばしました" in t for t in lines) and blur > 0, "引きのばしたときは、何倍かを知らせた")
IMG.delete()

print("記事の画像：うすい黄色の紙に、丸い枠と四角い枠を置き、風景をはめた")
sc, paper = scene(800, 400)
Gimp.Selection.all(sc)
fill_sel(sc, paper, "#fdf6e3")
shots = OUT / "frame_photo"
shots.mkdir(exist_ok=True)
for (kind, x, y, ww, hh) in (("ellipse", 60, 50, 300, 300), ("rect", 440, 80, 300, 240)):
    if kind == "ellipse":
        sc.select_ellipse(Gimp.ChannelOps.REPLACE, x, y, ww, hh)
    else:
        sc.select_rectangle(Gimp.ChannelOps.REPLACE, x, y, ww, hh)
    st, lines = run(sc, [paper], file=SORA)
    print("   ", lines[0])
Gimp.Selection.none(sc)
d = sc.duplicate()
gimp_io.export_image(d, shots / "step03-frame-after.png", "png")
d.delete()
shutil.copy2(SORA, shots / "step03-frame-before.png")
check(st == OK and (shots / "step03-frame-after.png").exists(), "はめる前の画像と、はめたあとの画像を書き出した（このツールの本当の出力）")
if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ
    for f in shots.glob("step03-frame-*.png"):
        shutil.copy2(f, Path(os.environ["GPM_SAVE_IMAGES"]) / f.name)
sc.delete()
print("GPM-TEST-OK")
