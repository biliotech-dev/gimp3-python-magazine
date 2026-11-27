# SPDX-License-Identifier: MIT
# Copyright (c) 2026 biliotech
# GIMP の中で動くテスト（ステップ3-60 和柄パターン）。AI は使わない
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
from gpm_core import gimp_io, wagara as W
PROC = "plug-in-gpm-wagara"
OK = Gimp.PDBStatusType.SUCCESS
src, dst = fresh_dirs("wagara")
FG, BG = "#1F3A5F", "#F4EFE6"


def run(**props):
    proc = Gimp.get_pdb().lookup_procedure(PROC)
    cfg = proc.create_config()
    cfg.set_property("run-mode", Gimp.RunMode.NONINTERACTIVE)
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


def colors(px):
    return len({px[i:i + 3] for i in range(0, len(px), 4)})


def middle(px, a, b):
    """柄の色 a でも地の色 b でもない（その間の）画素の数。"""
    a, b = bytes.fromhex(a[1:]), bytes.fromhex(b[1:])
    return sum(1 for i in range(0, len(px), 4) if px[i:i + 3] not in (a, b))


def chunks(path):
    raw, kinds, i = Path(path).read_bytes(), [], 8
    while i < len(raw):
        n, t = struct.unpack(">I4s", raw[i:i + 8])
        kinds.append(t.decode())
        i += 12 + n
    return sorted(set(kinds))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]


def size_of(p):
    im = load(p)
    s = (im.get_width(), im.get_height())
    im.delete()
    return s


print("0回目：環境設定")
prefs = gimp_io.export_prefs()
print("    " + "・".join(f"{gimp_io.PREF_NAMES[k]} {'はい' if v else 'いいえ'}" for k, v in prefs.items()))
check(all(prefs.values()), "メタデータを 5 つとも「書き出す」に決めた")

print("失敗 1：麻の葉を、本当の三角の高さ（120×√3）のまま描いて、整数のタイルでくり返した")
naive_h = W.naive_asanoha_height(120)
cut = int(naive_h)
im = W.draw("asanoha", 120, 2, 3, FG, BG, 120, cut + 42, period=naive_h)
bad = W.seam_error(W.read_rows(im, 40), W.read_rows(im, 40 + cut))   # 41 行目と、次のタイルの 41 行目
im.delete()
tw, th = W.tile_size("asanoha", 120)
im = W.draw("asanoha", 120, 2, 3, FG, BG, 120, th + 42)
good = W.seam_error(W.read_rows(im, 40), W.read_rows(im, 40 + th))
im.delete()
print(f"    本当の高さ {naive_h:.3f} → タイル {cut} 画素：つなぎ目で色のずれた画素 {bad} 個（横 120 画素のうち）")
print(f"    高さを {th} 画素に合わせて描く：つなぎ目で色のずれた画素 {good} 個")
check(bad > 0 and good == 0, "整数にしないまま描くと、つなぎ目で線がずれた")

print("失敗 2：青海波を、アンチエイリアスなしで描いた")
im = W.draw("seigaiha", 120, 2, 3, FG, BG, antialias=False)
px_off = W.read_rows(im, 0, im.get_height())
im.delete()
im = W.draw("seigaiha", 120, 2, 3, FG, BG)
px_on = W.read_rows(im, 0, im.get_height())
im.delete()
print(f"    なし：色の数 {colors(px_off)}・間の色の画素 {middle(px_off, FG, BG)} 個")
print(f"    あり：色の数 {colors(px_on)}・間の色の画素 {middle(px_on, FG, BG)} 個")
check(colors(px_off) == 2 and middle(px_on, FG, BG) > 100, "なしだと 2 色だけで、円のふちがギザギザ（ジャギー）になった")

print("失敗 3：同じ名前で、確かめずに書き出した")
p = dst / "wagara-asanoha-tile-96x166.png"
im = W.draw("asanoha", 96, 2, 3, FG, BG)
gimp_io.export_image(im, p, "png")
before = sha(p)
im.delete()
im = W.draw("asanoha", 96, 2, 3, "#C53D43", BG)
gimp_io.export_image(im, p, "png")
im.delete()
print(f"    1 回目 {before} → 2 回目 {sha(p)}")
check(before != sha(p), "前のファイルが、だまって上書きされた")
p.unlink()

print("1回目：見るだけ（麻の葉）")
st, n, lines = run(output_folder=dst)
show(lines)
check(st == OK and n == 0 and not any(dst.iterdir()), "見るだけでは、何も書き出さなかった")

print("2回目：作って書き出す（麻の葉・96・線 2）")
st, n, lines = run(output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
tile, sample = dst / "wagara-asanoha-tile-96x166.png", dst / "wagara-asanoha-1200x630.png"
print(f"    タイル {size_of(tile)}・見本 {size_of(sample)}")
check(st == OK and n == 2 and size_of(tile) == (96, 166) and size_of(sample) == (1200, 630), "タイル 96×166 と見本 1200×630 を書いた")
kinds = chunks(tile) + chunks(sample)
print(f"    PNG の中の種類：{' '.join(sorted(set(kinds)))}")
check(not set(kinds) & {"eXIf", "iTXt", "tEXt", "zTXt"}, "環境設定が「書き出す」でも、PNG に Exif・XMP・文字の情報は入っていない")

print("3回目：青海波（120・輪 3）")
st, n, lines = run(pattern="seigaiha", size=120, output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
im = W.draw("seigaiha", 120, 2, 3, FG, BG, 120, 82)
seam = W.seam_error(W.read_rows(im, 20), W.read_rows(im, 80))
im.delete()
print(f"    21 行目と 81 行目（次のタイルの 21 行目）で、色のずれた画素 {seam} 個")
check(st == OK and n == 2 and size_of(dst / "wagara-seigaiha-tile-120x60.png") == (120, 60) and seam == 0,
      "タイル 120×60 を書き、上下につないでもずれない")

print("4回目：市松（64・赤と白・640×640）")
st, n, lines = run(pattern="ichimatsu", size=64, color="#c53d43", background="#FFFFFF", width=640, height=640,
                   output_folder=dst, mode="write")
show(lines)
im = load(dst / "wagara-ichimatsu-640x640.png")
lay = im.get_layers()[0]
pick = {}
for x, y in ((16, 16), (48, 16), (48, 48), (624, 624)):
    pick[(x, y)] = bytes(lay.get_buffer().get(Gegl.Rectangle.new(x, y, 1, 1), 1.0, W.FMT, Gegl.AbyssPolicy.NONE))[:3].hex()
im.delete()
print("    " + "・".join(f"({x},{y}) #{v}" for (x, y), v in pick.items()))
check(pick[(16, 16)] == "c53d43" and pick[(48, 16)] == "ffffff" and pick[(48, 48)] == "c53d43" and pick[(624, 624)] == "c53d43",
      "左上と右下は赤、となりは白。色は小文字で書いても受け付けた")

print("5回目：同じ柄で、もう 1 回")
before = sha(tile)
st, n, lines = run(output_folder=dst, mode="write")
show([l for l in lines if l.startswith("→")])
check(st == OK and (dst / "wagara-asanoha-tile-96x166 (2).png").exists() and sha(tile) == before,
      "上書きせず、別の名前にした（前のファイルは変わっていない）")

print("6回目：断る場面")
listing = sorted(p.name for p in dst.iterdir())
res = []
for label, props in (("保存先を選ばずに書き出す", {"mode": "write"}),
                     ("色を名前で書いた", {"color": "red", "output_folder": dst, "mode": "write"}),
                     ("色に見えない文字が入っている", {"background": "#FFFFF\u202e", "output_folder": dst, "mode": "write"})):
    st, n, lines = run(**props)
    print(f"    {label}： {lines[0]}")
    res.append(st != OK)
check(all(res) and sorted(p.name for p in dst.iterdir()) == listing, "3 つとも断り、何も書き出さなかった")

if os.environ.get("GPM_SAVE_IMAGES"):          # 記事の画像を作り直すときだけ（3 つの見本を 400 画素ずつ並べる）
    save = Path(os.environ["GPM_SAVE_IMAGES"])
    parts = []
    for name in ("wagara-asanoha-1200x630.png", "wagara-seigaiha-1200x630.png"):
        im = load(dst / name)
        parts.append(W.read_rows(im, 0, 630))
        im.delete()
    im = W.draw("ichimatsu", 64, 2, 3, "#C53D43", "#F4EFE6", 1200, 630)
    parts.append(W.read_rows(im, 0, 630))
    im.delete()
    rows = b"".join(parts[k][y * 4800 + k * 1600:y * 4800 + k * 1600 + 1600] for y in range(630) for k in range(3))
    out = Gimp.Image.new(1200, 630, Gimp.ImageBaseType.RGB)
    lay = Gimp.Layer.new(out, "見本", 1200, 630, Gimp.ImageType.RGBA_IMAGE, 100, Gimp.LayerMode.NORMAL)
    out.insert_layer(lay, None, 0)
    buf = lay.get_buffer()
    buf.set(Gegl.Rectangle.new(0, 0, 1200, 630), W.FMT, rows)
    buf.flush()
    gimp_io.export_image(out, save / "step03-wagara.png", "png")
    out.delete()
print("GPM-TEST-OK")
