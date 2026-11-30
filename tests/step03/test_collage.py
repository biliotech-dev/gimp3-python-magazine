# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-40 写真コラージュ）。AI ではない手元の操作だけ。ネットにはつながない
import hashlib, os, shutil, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import collage, gimp_io
PROC = "plug-in-gpm-collage"
OK = Gimp.PDBStatusType.SUCCESS
BASE = OUT / "collage"
PH = BASE / "photos"
PH.mkdir(parents=True)


def run(**props):
    pr = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = pr.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
    for k, v in props.items():
        cfg.set_property(k.replace("_", "-"), Gio.File.new_for_path(str(v)) if isinstance(v, Path) else v)
    r = pr.run(cfg)
    if r.index(0) != OK:
        e = r.index(1)
        return r.index(0), [e.message if isinstance(e, GLib.Error) else str(e)], None
    return r.index(0), list(r.index(1)), r.index(2)


def photo(path, w, h, color, fmt="png"):
    """写真の代わり。上は明るい空、下は地面の色、左の端に濃い帯（切られたかが分かる）、真ん中に黒い点。"""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    sky = "#%02x%02x%02x" % tuple((v + 255 * 2) // 3 for v in c)
    img = Gimp.Image.new(w, h, Gimp.ImageBaseType.RGB)
    gimp_io.add_rect_layer(img, None, "地面", 0, 0, w, h, color)
    gimp_io.add_rect_layer(img, None, "空", 0, 0, w, h * 45 // 100, sky)
    gimp_io.add_rect_layer(img, None, "左の端", 0, 0, max(2, w // 20), h, "#333333")
    gimp_io.add_rect_layer(img, None, "点", w // 2 - 6, h // 2 - 6, 12, 12, "#000000")
    img.flatten()
    gimp_io.export_image(img, path, fmt, 95)
    img.delete()
    return path


def look(img, x, y):
    d = img.duplicate()
    d.flatten()
    v = "#" + bytes(d.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, "R'G'B' u8",
                                                        Gegl.AbyssPolicy.NONE)).hex()
    d.delete()
    return v


def frames(img):
    return [l for l in reversed(img.get_layers()) if l.get_name().startswith("枠 ")]


def box(l):
    _, x, y = l.get_offsets()
    return (x, y, l.get_width(), l.get_height())


def sha(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file() and not p.is_symlink()}


photo(PH / "a_land.png", 300, 200, "#d04040")
photo(PH / "b_port.jpg", 200, 300, "#40a040", "jpeg")
photo(PH / "c_square.png", 240, 240, "#4060d0")
photo(PH / "d_wide.png", 400, 100, "#e0b020")
before = sha(PH)
n_images = len(Gimp.get_images())

print("1回目：田の字（4 枠）・1000×700・すき間 12・外の余白 24・枠いっぱい")
st, lines, im = run(input_folder=PH, template="grid4", width=1000, height=700, gap=12, margin=24)
for t in lines:
    print("    " + t)
want = collage.cells("grid4", 1000, 700, 12, 24)
got = [box(l) for l in frames(im)]
g = collage.gaps_of(got, 1000, 700)
print(f"    レイヤーの枠：{got}")
print(f"    外の余白（左・上・右・下）{g['outer']}・すき間 {g['inner']}")
check(st == OK and got == want and g == {"outer": [24, 24, 24, 24], "inner": [12]},
      "4 枚とも枠ぴったりのレイヤーになり、外の余白は 4 辺とも 24、すき間はどこも 12")
centers = [look(im, x + w // 2, y + h // 2) for x, y, w, h in want]
print(f"    枠の真ん中の色：{centers}")
check(all(c == "#000000" for c in centers), "横長・縦長・正方形・とても横長のどれも、写真の真ん中（黒い点）が枠の真ん中に来た")
print("    メニューの場所：" + str(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths()))
check(Gimp.get_pdb().lookup_procedure(PROC).get_menu_paths() == ["<Image>/File/GPM"], "新しい画像を開くツールなので、メニューは「ファイル」")
im1 = im

print("2回目：左に大きく 1 枚・右に 2 枚（3 枠）・全部見せる")
st, lines, im = run(input_folder=PH, template="big_left", width=900, height=600, gap=10, margin=20, fit="contain", background="#f5f0e6")
for t in lines:
    print("    " + t)
cells = collage.cells("big_left", 900, 600, 10, 20)
inside = all(b[0] >= c[0] and b[1] >= c[1] and b[0] + b[2] <= c[0] + c[2] and b[1] + b[3] <= c[1] + c[3]
             for b, c in zip([box(l) for l in frames(im)], cells))
corner = look(im, cells[0][0] + 2, cells[0][1] + 2)
mid = [look(im, x + w // 2, y + h // 2) for x, y, w, h in cells]
print(f"    大きい枠の左上の色 {corner}・枠の真ん中の色 {mid}")
check(st == OK and inside and corner == "#f5f0e6" and all(c == "#000000" for c in mid) and any("入れなかった写真：d_wide.png" in t for t in lines),
      "3 枚とも枠の中に全部見え、すき間は地の色。4 枚目の d_wide.png は「入れなかった写真」に出た")
im.delete()

print("3回目：写真が足りないとき")
few = BASE / "few"
few.mkdir()
shutil.copy2(PH / "a_land.png", few)
shutil.copy2(PH / "c_square.png", few)
st, lines, im = run(input_folder=few, template="big_top", width=800, height=800)
for t in lines:
    print("    " + t)
names = [l.get_name() for l in frames(im)]
check(st == OK and names[2:] == ["枠 3（写真なし）", "枠 4（写真なし）"] and look(im, *[v + 5 for v in collage.cells("big_top", 800, 800, 12, 24)[3][:2]]) == "#d9d9d9",
      "2 枚しかないと、残りの 2 枠は灰色のレイヤー「写真なし」で残した")
im.delete()

print("4回目：はめない写真（フォルダの中）")
mix = BASE / "mixed"
mix.mkdir()
shutil.copy2(PH / "c_square.png", mix / "01_good.png")
outside = photo(BASE / "outside.png", 50, 50, "#ff00ff")
os.symlink(outside, mix / "02_link.png")
shutil.copy2(PH / "a_land.png", mix / ".03_hidden.png")
(mix / "04_text.png").write_text("これは写真ではない")
good = (PH / "a_land.png").read_bytes()
(mix / "05_cut.png").write_bytes(good[:len(good) // 2])
(mix / "06_tail.png").write_bytes(good + b"PK\x03\x04" + b"\x00" * 30)
(mix / "07_huge.png").write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 40000, 40000) + b"\x08\x06\x00\x00\x00")
(mix / "08_empty.jpg").write_bytes(b"")
(mix / "09_note.txt").write_text("メモ")
(mix / "10_sub").mkdir()
shutil.copy2(PH / "a_land.png", mix / "10_sub" / "inside.png")
st, lines, im = run(input_folder=mix, template="strip3", width=600, height=400)
for t in lines:
    print("    " + t)
used = [l.get_name() for l in frames(im)]
check(st == OK and used == ["枠 1：01_good.png", "枠 2（写真なし）", "枠 3（写真なし）"] and sum(t.startswith("入れなかった写真：") for t in lines) == 7,
      "はめたのは 01_good.png だけ。リンク・文字・途中で切れた・後ろにデータ・頭だけ巨大・空・.txt の 7 つは理由つきで入れず、隠しファイルとサブフォルダは見なかった")
im.delete()

print("5回目：断る設定")
empty = BASE / "empty"
empty.mkdir()
res = []
for what, kw in (("すき間 400（枠が小さすぎる）", dict(input_folder=PH, width=500, height=500, gap=400)),
                 ("地の色 red", dict(input_folder=PH, background="red")),
                 ("写真のないフォルダ", dict(input_folder=empty)),
                 ("フォルダを選ばない", dict())):
    st, lines, im = run(**kw)
    print(f"    {what}： {lines[0]}")
    res.append(st != OK)
check(all(res) and len(Gimp.get_images()) == n_images + 1, "4 つとも断り、途中まで作った画像も残さなかった")

print("6回目：元の写真")
check(sha(PH) == before and sorted(p.name for p in PH.iterdir()) == sorted(before) and im1.get_file() is None,
      "元の写真は 4 枚とも中身が同じで、フォルダに新しいファイルも増えず、作った画像は保存していない")

print("7回目：向きの印（EXIF）がついた JPEG・名前に「²」・画素の合計")
def with_orientation(data, v):
    """JPEG の頭（SOI のすぐ後ろ）に、向き v だけを書いた EXIF（APP1）を入れる。"""
    tiff = b"II*\x00" + struct.pack("<IH", 8, 1) + struct.pack("<HHIHH", 0x0112, 3, 1, v, 0) + struct.pack("<I", 0)
    seg = b"Exif\x00\x00" + tiff
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(seg) + 2) + seg + data[2:]


turn = BASE / "turn"
turn.mkdir()
plain = photo(BASE / "plain.jpg", 300, 200, "#d04040", "jpeg")
(turn / "1_turned.jpg").write_bytes(with_orientation(plain.read_bytes(), 6))
shutil.copy2(PH / "c_square.png", turn / "1²2.png")
print(f"    1_turned.jpg：ファイルの頭は 300×200、EXIF の向き {collage.jpeg_orientation((turn / '1_turned.jpg').read_bytes())}（右へ 90 度回して見せる）")
st, lines, im = run(input_folder=turn, template="grid4", width=600, height=600)
for t in lines:
    print("    " + t)
c = collage.cells("grid4", 600, 600, 12, 24)[0]
ok_names = st == OK and [l.get_name() for l in frames(im)][:2] == ["枠 1：1_turned.jpg", "枠 2：1²2.png"]
left = look(im, c[0] + 10, c[1] + c[3] // 2)
right = look(im, c[0] + c[2] - 10, c[1] + c[3] // 2)
print(f"    枠 1 の左の端の色 {left}・右の端の色 {right}（回したので、空が右に来る）")
bright = lambda h: sum(int(h[i:i + 2], 16) for i in (1, 3, 5))
check(ok_names and any("1_turned.jpg（200×300" in t for t in lines) and bright(right) > bright(left) + 100,
      "向きの印 6 の JPEG は、GIMP が回した 200×300 で受け入れ、空が右に来た。名前に「²」がある写真でも止まらずに並べた")
if im is not None:
    im.delete()
big = BASE / "big"
big.mkdir()


def gray_png(path, w, h):
    """中身が全部黒の、グレーの PNG（形は正しい。圧縮すると小さい）。"""
    z = zlib.compress((b"\x00" + bytes(w)) * h, 9)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", z) + chunk(b"IEND", b""))
    return path


gray_png(big / "a.png", 8000, 7000)
gray_png(big / "b.png", 8000, 7000)
print(f"    big：8000×7000 の PNG が 2 枚（ファイルは {(big / 'a.png').stat().st_size:,} バイトずつ）")
n0 = len(Gimp.get_images())
st, lines, im = run(input_folder=big, template="grid4", width=600, height=600)
print(f"    {lines[0]}")
check(st != OK and "画素の合計" in lines[0] and len(Gimp.get_images()) == n0,
      "写真の画素の合計が 1 億を超えるので、読みこむ前に断り、画像も作らなかった")

print("失敗 1：写真を、枠の大きさにそのまま拡大・縮小した")
t = Gimp.Image.new(1000, 700, Gimp.ImageBaseType.RGB)
l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, t, Gio.File.new_for_path(str(PH / "d_wide.png")))
t.insert_layer(l, None, 0)
x, y, w, h = want[0]
r0 = l.get_width() / l.get_height()
l.scale(w, h, False)
print(f"    縦横比 {r0:.2f} → {l.get_width() / l.get_height():.2f}（{l.get_width()}×{l.get_height()}）")
check(abs(r0 - l.get_width() / l.get_height()) > 2, "とても横長の写真（4:1）が、つぶれた")
t.delete()

print("失敗 2：枠いっぱいに拡大して、真ん中に置いただけ（切らない）")
t = Gimp.Image.new(1000, 700, Gimp.ImageBaseType.RGB)
gimp_io.add_rect_layer(t, None, "地", 0, 0, 1000, 700, "#ffffff")
for i, name in enumerate(("a_land.png", "d_wide.png")):
    l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, t, Gio.File.new_for_path(str(PH / name)))
    t.insert_layer(l, None, 0)
    px, py, pw, ph = collage.place(l.get_width(), l.get_height(), want[i], "cover")
    l.scale(pw, ph, False)
    l.set_offsets(px, py)
    print(f"    {name}：枠 {want[i]} → レイヤー {box(l)}")
print(f"    枠 1 の真ん中の色 {look(t, want[0][0] + want[0][2] // 2, want[0][1] + want[0][3] // 2)}・すき間の色 {look(t, 500, 100)}")
check(look(t, 500, 100) != "#ffffff" and look(t, want[0][0] + want[0][2] // 2, want[0][1] + want[0][3] // 2) != "#000000",
      "2 枚目の横長の写真が左の枠とすき間にはみ出し、1 枚目の真ん中をかくした")
t.delete()

print("失敗 3：切るときの向き（resize のずらす量）を逆にした")
t = Gimp.Image.new(1000, 700, Gimp.ImageBaseType.RGB)
l = Gimp.file_load_layer(Gimp.RunMode.NONINTERACTIVE, t, Gio.File.new_for_path(str(PH / "d_wide.png")))
t.insert_layer(l, None, 0)
bx, by, bw, bh = want[0]
px, py, pw, ph = collage.place(400, 100, want[0], "cover")
l.scale(pw, ph, False)
l.set_offsets(px, py)
l.resize(bw, bh, bx - px, by - py)
l.set_offsets(bx, by)
print(f"    ずらす量 {bx - px},{by - py}（正しくは {px - bx},{py - by}）・枠の真ん中の色 {look(t, bx + bw // 2, by + bh // 2)}・左の端の色 {look(t, bx + 2, by + bh // 2)}")
check(look(t, bx + bw // 2, by + bh // 2) != "#000000", "写真の真ん中ではなく、端のほう（何もないところ）が枠に残った")
t.delete()

print("記事の画像：上に大きく 1 枚・下に 3 枚（1080×1080）")
st, lines, im = run(input_folder=PH, template="big_top", width=1080, height=1080, gap=16, margin=32, background="#ffffff")
for t in lines[:1]:
    print("    " + t)
shots = OUT / "collage_img"
shots.mkdir(parents=True, exist_ok=True)
d = im.duplicate()
d.scale(540, 540)
gimp_io.export_image(d, shots / "step03-collage.png", "png")
d.delete()
check(st == OK and (shots / "step03-collage.png").exists(), "記事の画像を書き出した")
if os.environ.get("GPM_SAVE_IMAGES"):
    shutil.copy2(shots / "step03-collage.png", Path(os.environ["GPM_SAVE_IMAGES"]) / "step03-collage.png")
print("GPM-TEST-OK")
