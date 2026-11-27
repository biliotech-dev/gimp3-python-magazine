# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-61 写真から配色パレット）。AI は使わない
# 環境設定の「メタデータを書き出す」を 5 つとも yes にして動かす（run_batch_test.py が gimprc に書く）
# GPM-GIMPRC: (export-metadata-exif yes)
# GPM-GIMPRC: (export-metadata-xmp yes)
# GPM-GIMPRC: (export-metadata-iptc yes)
# GPM-GIMPRC: (export-thumbnail yes)
# GPM-GIMPRC: (export-comment yes)
import hashlib, os, random, struct, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.environ["GPM_REPO"], "tests"))
from gimp_testlib import *
from gi.repository import GLib, Gegl, Gio
from gpm_core import gimp_io, palette as P
from gpm_core.pixel import parse_gpl
PROC = "plug-in-gpm-palette"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("palette")
FMT = "R'G'B'A u8"
W, H = 600, 400
SKY, SEA, HILL = (70, 130, 200), (240, 140, 40), (30, 70, 40)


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
        return r.index(0), 0, [], [e.message if isinstance(e, GLib.Error) else str(e)]
    return r.index(0), r.index(1), list(r.index(2)), list(r.index(3))


def show(lines):
    for l in lines:
        print("    " + l)


def scene(transparent=False):
    """夕方の景色のような絵：上 50% が空、30% が夕日の色の海、下 20% が丘。どれもざらつき（±10）つき。
    transparent=True なら、左上の 300×100 を透明にする（下の色は黒のまま）。"""
    rnd = random.Random(7)
    buf = bytearray()
    for y in range(H):
        base = SKY if y < 200 else SEA if y < 320 else HILL
        for x in range(W):
            if transparent and y < 100 and x < 300:
                buf += b"\x00\x00\x00\x00"
            else:
                buf += bytes(min(255, max(0, v + rnd.randint(-10, 10))) for v in base) + b"\xff"
    img = Gimp.Image.new(W, H, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(img, "景色", W, H, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    img.insert_layer(lay, None, 0)
    b = lay.get_buffer()
    b.set(Gegl.Rectangle.new(0, 0, W, H), FMT, bytes(buf))
    b.flush()
    img.clean_all()
    return img, bytes(buf)


def chunks(path):
    raw, kinds, i = Path(path).read_bytes(), [], 8
    while i < len(raw):
        n, t = struct.unpack(">I4s", raw[i:i + 8])
        kinds.append(t.decode())
        i += 12 + n
    return sorted(set(kinds))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


def pick(path, x, y):
    im = load(path)
    v = bytes(im.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, FMT, Gegl.AbyssPolicy.NONE))[:3]
    im.delete()
    return "#" + v.hex().upper()


font = Gimp.Font.get_by_name("Noto Sans CJK JP Bold")
print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()) and font is not None, "メタデータを 5 つとも「書き出す」に決め、書体 Noto Sans CJK JP Bold がある")

img, raw = scene()
px, _ = P.pixels(raw)
print("失敗 1：全部の画素の平均を、代表の色にした")
mean = P.naive_mean(px)
print(f"    平均の色：{P.hex_of(mean)}（この色から 40 以内の画素は {P.near_share(px, mean) * 100:.1f}%）")
check(P.near_share(px, mean) < 0.02, "空・海・丘を混ぜた濁った色になり、写真の中にほとんどない色だった")

print("失敗 2：まったく同じ色を数えて、多い順に 5 色")
top = P.naive_top(px, 5)
print(f"    {'・'.join(P.hex_of(c) for c in top)}（いちばん近い 2 色の距離 {P.min_gap(top):.1f}）")
good = [c for c, _ in P.median_cut(px, 5)]
print(f"    メディアンカット：{'・'.join(P.hex_of(c) for c in good)}（いちばん近い 2 色の距離 {P.min_gap(good):.1f}）")
check(P.min_gap(top) < 12 and P.min_gap(good) > P.MERGE_GAP, "ざらつきのせいで、ほとんど同じ色ばかり 5 つ並んだ")

print("失敗 3：透明な画素も数えた")
timg, traw = scene(transparent=True)
allpx = [(traw[i], traw[i + 1], traw[i + 2]) for i in range(0, len(traw), 4)]
bad = P.median_cut(allpx, 4)
print(f"    {'・'.join(f'{P.hex_of(c)}（{s * 100:.0f}%）' for c, s in bad)}")
check(any(sum(c) < 30 for c, _ in bad), "透明の下に残っていた黒が、代表の色に入った")

print("1回目：見るだけ（3 色）")
dirty = img.is_dirty()
st, n, cols, lines = run(img, count=3, output_folder=dst)
show(lines)
shares = [l for l in lines if l[:2] in ("1.", "2.", "3.")]
cols1 = cols
check(st == OK and n == 0 and len(cols) == 3 and not any(dst.iterdir()), "3 色を出し、何も書き出さなかった")
check(["（50%）" in shares[0], "（30%）" in shares[1], "（20%）" in shares[2]] == [True] * 3
      and all(P.dist(tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)), w) < 10 for c, w in zip(cols, (SKY, SEA, HILL))),
      "空 50%・海 30%・丘 20% の色を、それぞれの色の近くで取り出した")
old = P.median_cut(px, 3, split="median")
print(f"    昔ながらの半分割り：{'・'.join(f'{P.hex_of(c)}（{s * 100:.0f}%）' for c, s in old)}")

print("2回目：作って書き出す（6 色・名前「夕日の丘」）")
st, n, cols, lines = run(img, count=6, name="夕日の丘", output_folder=dst, mode="write")
show(lines)
png, gpl = dst / "palette-6.png", dst / "palette-6.gpl"
txt = gpl.read_text(encoding="utf-8")
print("    " + " | ".join(txt.splitlines()[:5]))
got = ["#%02X%02X%02X" % c for c in parse_gpl(txt)]
check(st == OK and n == 2 and len(cols) == 3 and got == cols, "似た色をまとめて 3 色になり、.gpl を GIMP の読み方で読み直すと同じ 3 色")
sw = [pick(png, 200 * 0 + 100, 100), pick(png, 400 + 100, 100), pick(png, 800 + 100, 100)]
print(f"    色見本の 3 本の帯の色：{'・'.join(sw)}")
kinds = chunks(png)
print(f"    PNG の中の種類：{' '.join(kinds)}")
check(sw == cols and not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"},
      "色見本の帯は同じ色で、PNG に Exif・XMP・文字の情報は入っていない")
check(img.is_dirty() == dirty and len(img.get_layers()) == 1, "開いている画像は変わっていない（レイヤー 1 枚のまま、未保存の印もつかない）")

print("3回目：左上が透明な絵（見るだけ・4 色）")
st, n, cols, lines = run(timg, count=4, output_folder=dst)
show(lines)
check(st == OK and not any(sum(int(c[i:i + 2], 16) for i in (1, 3, 5)) < 30 for c in cols)
      and any(l.startswith("透明に近い画素") for l in lines), "透明な画素は数えず、黒は入らなかった")

print("4回目：並べ方（明るい順・色相の順）")
got = {}
for how in ("light", "hue"):
    st, n, got[how], lines = run(img, count=3, order=how, output_folder=dst)
    print(f"    {P.ORDERS[how]}：{'・'.join(got[how])}")
sky, sea, hill = cols1
check(got["light"] == [sea, sky, hill] and got["hue"] == [sea, hill, sky], "明るい順は海・空・丘、色相の順は海（橙）・丘（緑）・空（青）")

print("5回目：同じ名前で、もう 1 回")
before = sha(gpl)
st, n, cols, lines = run(img, count=6, name="夕日の丘", output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "palette-6 (2).gpl").exists() and (dst / "palette-6 (2).png").exists() and sha(gpl) == before,
      "上書きせず、別の名前にした（前のファイルは変わっていない）")

print("6回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("保存先を選ばずに書き出す", {"mode": "write"}),
                     ("名前に改行を入れて、.gpl に行を足そうとした", {"name": "海\nName: 偽物", "output_folder": dst, "mode": "write"}),
                     ("名前に見えない文字", {"name": "夕日\u202eの丘", "output_folder": dst, "mode": "write"}),
                     ("ない書体", {"font": "存在しない書体", "output_folder": dst, "mode": "write"})):
    st, n, cols, lines = run(img, count=6, **props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing, "4 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（上に絵、下に色見本）
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    sw_img = load(png)
    swp = bytes(sw_img.get_layers()[0].get_buffer().get(Gegl.Rectangle.new(0, 0, 1200, 400), 1.0, FMT, Gegl.AbyssPolicy.NONE))
    sw_img.delete()
    white = b"\xff\xff\xff\xff" * 300
    rows = b"".join(white + raw[y * W * 4:(y + 1) * W * 4] + white for y in range(H))
    out = Gimp.Image.new(1200, 800, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(out, "見本", 1200, 800, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    out.insert_layer(lay, None, 0)
    b = lay.get_buffer()
    b.set(Gegl.Rectangle.new(0, 0, 1200, 800), FMT, rows + swp)
    b.flush()
    gimp_io.export_image(out, save / "step03-palette.png", "png")
    out.delete()
img.delete()
timg.delete()
print("GPM-TEST-OK")
